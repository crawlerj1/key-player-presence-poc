from datetime import datetime

from app.config import REQUIRED_ROLES
from app.logger import logger
from app.schema import KeyPlayer, KPPResult
from app.service.absence_checks import run_absence_checks
from app.service.assembler import assemble_result
from app.service.cc_trap import is_real_relationship
from app.service.crm_check import run_crm_check
from app.service.llm_classifier import classify_contact
from app.service.llm_secondary_classifier import classify_secondary_role
from app.service.loader import _parse_timestamp


def _apply_window(input_bundle: dict, window: dict | None) -> dict:
    if not window:
        return input_bundle

    start = window.get("start")
    end = window.get("end")
    if not start or not end:
        return input_bundle

    return {
        "crm": input_bundle["crm"],
        "calendar": {
            "events": [
                e
                for e in input_bundle["calendar"]["events"]
                if start <= _parse_timestamp(e["timestamp"]) <= end
            ]
        },
        "emails": {
            "threads": [
                {
                    **thread,
                    "messages": [
                        m
                        for m in thread["messages"]
                        if start <= _parse_timestamp(m["timestamp"]) <= end
                    ],
                }
                for thread in input_bundle["emails"]["threads"]
            ]
        },
        "transcripts": {
            "meetings": [
                m
                for m in input_bundle["transcripts"]["meetings"]
                if start <= _parse_timestamp(m["timestamp"]) <= end
            ]
        },
    }


async def run_pipeline(
    deal_id: str,
    input_bundle: dict,
    evaluation_date: datetime,
    window: dict | None = None,
) -> KPPResult:
    """
    Top-level orchestrator. Calls each stage in order.
    Stage 1: Identification (CRM -> CC-Trap -> LLM inference)
    Stage 2: Absence detection (pure logic)
    Stage 3: Assembly
    """
    try:
        input_bundle = _apply_window(input_bundle, window)

        if window:
            logger.info(
                {
                    "msg": "pipeline: window applied",
                    "data": {
                        "deal_id": deal_id,
                        "start": str(window.get("start")),
                        "end": str(window.get("end")),
                        "events_kept": len(input_bundle["calendar"]["events"]),
                        "messages_kept": sum(
                            len(t["messages"]) for t in input_bundle["emails"]["threads"]
                        ),
                        "meetings_kept": len(input_bundle["transcripts"]["meetings"]),
                    },
                }
            )

        crm_players = run_crm_check(input_bundle["crm"]["contacts"], evaluation_date)
        crm_assigned_refs = {kp.contact_ref for kp in crm_players}

        unassigned_contacts = [
            c
            for c in input_bundle["crm"]["contacts"]
            if  c["contact_ref"] not in crm_assigned_refs
          ]

        inferred_players: list[KeyPlayer] = []

        for contact in unassigned_contacts:
            contact_ref = contact["contact_ref"]

            has_email_relationship = is_real_relationship(
                contact_ref, input_bundle["emails"]["threads"]
            )

            has_transcript_evidence = any(
                seg["speaker_ref"] == contact_ref
                for mtg in input_bundle["transcripts"]["meetings"]
                for seg in mtg["segments"]
            )

            has_calendar_evidence = any(
                attendee["contact_ref"] == contact_ref and attendee["attended"]
                for event in input_bundle["calendar"]["events"]
                for attendee in event["attendees"]
            )

            logger.info(
                {
                    "msg": "pipeline: cc_trap evidence check",
                    "data": {
                        "contact_ref": contact_ref,
                        "has_email": has_email_relationship,
                        "has_transcript": has_transcript_evidence,
                        "has_calendar": has_calendar_evidence,
                    },
                }
            )

            if not (has_email_relationship or has_transcript_evidence or has_calendar_evidence):
                logger.info(
                    {
                        "msg": "pipeline: cc_trap blocked contact",
                        "data": {"contact_ref": contact_ref},
                    }
                )
                continue

            segments = [
                {**seg, "meeting_ref": mtg["meeting_ref"], "timestamp": mtg["timestamp"]}
                for mtg in input_bundle["transcripts"]["meetings"]
                for seg in mtg["segments"]
                if seg["speaker_ref"] == contact_ref
            ]

            sent_emails = [
                {**msg, "thread_ref": thr["thread_ref"]}
                for thr in input_bundle["emails"]["threads"]
                for msg in thr["messages"]
                if msg["sender_ref"] == contact_ref
            ]

            if not segments and not sent_emails:
                logger.info(
                    {
                        "msg": "pipeline: no evidence for contact, skipping inference",
                        "data": {"contact_ref": contact_ref},
                    }
                )
                continue

            kp = await classify_contact(
                crm_context=contact.get("role"),
                contact_ref=contact_ref,
                transcript_segments=segments,
                email_bodies=sent_emails,
                evaluation_date=evaluation_date,
            )
            if kp:
                inferred_players.append(kp)

        # Pass 2: for each CRM-assigned contact, check whether they also
        # independently qualify for one of the remaining two roles.
        secondary_players: list[KeyPlayer] = []

        for crm_kp in crm_players:
            contact_ref = crm_kp.contact_ref

            has_email_relationship = is_real_relationship(
                contact_ref, input_bundle["emails"]["threads"]
            )

            has_transcript_evidence = any(
                seg["speaker_ref"] == contact_ref
                for mtg in input_bundle["transcripts"]["meetings"]
                for seg in mtg["segments"]
            )

            has_calendar_evidence = any(
                attendee["contact_ref"] == contact_ref and attendee["attended"]
                for event in input_bundle["calendar"]["events"]
                for attendee in event["attendees"]
            )

            logger.info(
                {
                    "msg": "pipeline: secondary role cc_trap evidence check",
                    "data": {
                        "contact_ref": contact_ref,
                        "existing_role": crm_kp.role,
                        "has_email": has_email_relationship,
                        "has_transcript": has_transcript_evidence,
                        "has_calendar": has_calendar_evidence,
                    },
                }
            )

            if not (has_email_relationship or has_transcript_evidence or has_calendar_evidence):
                logger.info(
                    {
                        "msg": "pipeline: secondary role cc_trap blocked contact",
                        "data": {"contact_ref": contact_ref},
                    }
                )
                continue

            segments = [
                {**seg, "meeting_ref": mtg["meeting_ref"], "timestamp": mtg["timestamp"]}
                for mtg in input_bundle["transcripts"]["meetings"]
                for seg in mtg["segments"]
                if seg["speaker_ref"] == contact_ref
            ]

            sent_emails = [
                {**msg, "thread_ref": thr["thread_ref"]}
                for thr in input_bundle["emails"]["threads"]
                for msg in thr["messages"]
                if msg["sender_ref"] == contact_ref
            ]

            if not segments and not sent_emails:
                logger.info(
                    {
                        "msg": "pipeline: no evidence for secondary role, skipping",
                        "data": {"contact_ref": contact_ref},
                    }
                )
                continue

            second_kp = await classify_secondary_role(
                contact_ref=contact_ref,
                existing_role=crm_kp.role,
                transcript_segments=segments,
                email_bodies=sent_emails,
                evaluation_date=evaluation_date,
            )
            if second_kp:
                secondary_players.append(second_kp)

        key_players = crm_players + inferred_players + secondary_players

        logger.info(
            {
                "msg":"KEY PLAYER DATA FROM FIRST HALF",
                "data":{
                    "key_players":key_players
                }
            }
        
       )
        identified_roles = {kp.role for kp in key_players}

        absence_results = {}
        role_evidence = {}
        for role in REQUIRED_ROLES:
            logger.info(
                {
                    "msg": "pipeline: absence check contact_ref lookup",
                    "data": {
                        "role": role,
                        "contact_ref": None,
                        "key_players_roles": [kp.role for kp in key_players],
                    },
                }
            )

            for kp in key_players:
                logger.debug(
                    {
                        "msg": "pipeline: key_player role type check",
                        "data": {
                            "kp_role": kp.role,
                            "kp_role_type": type(kp.role).__name__,
                            "comparing_against": role,
                            "comparing_against_type": type(role).__name__,
                            "equal": kp.role == role,
                        },
                    }
                )

            contact_ref = None
            for kp in key_players:
                if kp.role == role:
                    contact_ref = kp.contact_ref
                    break

            logger.info(
                {
                    "msg": "pipeline: absence check contact_ref lookup",
                    "data": {
                        "role": role,
                        "contact_ref": contact_ref,
                        "key_players_roles": [kp.role for kp in key_players],
                    },
                }
            )

            logger.info({
                "msg":"Watch OUT the DATA Going in the absence",
                "data":{
                    "role":role,
                    "contact_ref":contact_ref,
                    "crm_contacts":input_bundle["crm"]["contacts"],
                    "transcripts":input_bundle["calendar"]["events"],
                    "email_threads":input_bundle["emails"]["threads"],
                    "transcripts":input_bundle["transcripts"]["meetings"],
                   "identified_roles":identified_roles,
                    "evaluation_date":evaluation_date,
                }

                })

            absence_results[role] = run_absence_checks(
                role=role,
                contact_ref=contact_ref,
                crm_contacts=input_bundle["crm"]["contacts"],
                calendar_events=input_bundle["calendar"]["events"],
                email_threads=input_bundle["emails"]["threads"],
                transcripts=input_bundle["transcripts"]["meetings"],
                identified_roles=identified_roles,
                evaluation_date=evaluation_date,
            )

            if contact_ref is None:
                role_evidence[role] = {
                    "transcript_segments": [],
                    "email_bodies": [],
                    "calendar_events": [],
                }
            else:
                transcript_segments = []

                for meeting in input_bundle["transcripts"]["meetings"]:
                    for segment in meeting["segments"]:
                        if segment["speaker_ref"] == contact_ref:
                            segment_data = segment.copy()
                            segment_data["meeting_ref"] = meeting["meeting_ref"]
                            segment_data["timestamp"] = meeting["timestamp"]
                            transcript_segments.append(segment_data)


                email_bodies = []

                for thread in input_bundle["emails"]["threads"]:
                    for message in thread["messages"]:
                        if message["sender_ref"] == contact_ref:
                            message_data = message.copy()
                            message_data["thread_ref"] = thread["thread_ref"]
                            email_bodies.append(message_data)


                calendar_events = []

                for event in input_bundle["calendar"]["events"]:
                    for attendee in event["attendees"]:
                        if attendee["contact_ref"] == contact_ref:
                            calendar_events.append(event)
                            break


                role_evidence[role] = {
                    "transcript_segments": transcript_segments,
                    "email_bodies": email_bodies,
                    "calendar_events": calendar_events,
                }

        return await assemble_result(deal_id, key_players, absence_results, role_evidence, evaluation_date)

    except Exception as err:
        logger.error(
            {
                "msg": "pipeline: failed",
                "err": err,
                "code": "PIPELINE_FAILED",
                "data": {"deal_id": deal_id},
            }
        )
        raise
