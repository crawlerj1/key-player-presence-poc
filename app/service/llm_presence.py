from datetime import datetime

from app.config import settings
from app.helpers.baseService import BaseService
from app.helpers.prompts import (build_presence_calendar_lines,
                                 build_presence_system_prompt,
                                 build_presence_user_prompt)
from app.logger import logger
from app.schema import AbsencePatternEnum, EvidenceEntry, LLMPresenceResult
from app.schema.llm import LLMPresenceResultRaw

_VALID_PATTERNS: set[str] = set(AbsencePatternEnum.__args__)


async def classify_presence(
    role: str,
    contact_ref: str | None,
    transcript_segments: list[dict],
    email_bodies: list[dict],
    calendar_events: list[dict],
    evaluation_date: datetime,
) -> LLMPresenceResult | None:
    if contact_ref is None:
        return LLMPresenceResult(
            role=role,
            state="absent",
            absence_patterns=["absent_entirely"],
            confidence=0.90,
            evidence=[
                EvidenceEntry(
                    source_system="crm",
                    event_ref="none",
                    timestamp=evaluation_date,
                    summary="No contact identified for this role in any source.",
                )
            ],
        )

    try:
        system_prompt = build_presence_system_prompt()
        user_prompt = build_presence_user_prompt(
            role, contact_ref, transcript_segments, email_bodies, calendar_events, evaluation_date
        )

        calendar_block_lines = build_presence_calendar_lines(contact_ref, calendar_events)
        logger.debug(
            {
                "msg": "llm_presence: calendar evidence sent",
                "data": {
                    "contact_ref": contact_ref,
                    "role": role,
                    "calendar_lines": calendar_block_lines,
                },
            }
        )

        raw: LLMPresenceResultRaw | None = await BaseService.agno_llm_caller(
            provider=settings.LLM_PROVIDER,
            llm_model=settings.LLM_PRESENCE_MODEL,
            api_key=settings.LLM_API_KEY,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema=LLMPresenceResultRaw,
            max_token=settings.LLM_MAX_TOKENS,
        )

        logger.debug(
            {
                "msg": "llm_presence: raw response",
                "data": {"role": role, "raw": str(raw)[:200]},
            }
        )

        if not isinstance(raw, LLMPresenceResultRaw):
            logger.warning(
                {
                    "msg": "llm_presence: no result",
                    "data": {"role": role, "contact_ref": contact_ref},
                }
            )
            return None

        if transcript_segments:
            source_system = "transcript"
            latest = max(transcript_segments, key=lambda s: s["timestamp"])
            event_ref = latest["segment_ref"]
            timestamp = latest["timestamp"]
        elif email_bodies:
            source_system = "email"
            latest = max(email_bodies, key=lambda m: m["timestamp"])
            event_ref = latest["message_ref"]
            timestamp = latest["timestamp"]
        else:
            source_system = "calendar"
            event_ref = f"contact-{contact_ref}-{role}"
            timestamp = evaluation_date

        evidence = [
            EvidenceEntry(
                source_system=source_system,
                event_ref=event_ref,
                timestamp=timestamp,
                summary=phrase,
            )
            for phrase in raw.evidence_phrases
        ] or [
            EvidenceEntry(
                source_system=source_system,
                event_ref=event_ref,
                timestamp=timestamp,
                summary="No supporting evidence phrases returned by the model.",
            )
        ]

        result = LLMPresenceResult(
            role=role,
            state=raw.state,
            absence_patterns=[p for p in raw.absence_patterns if p in _VALID_PATTERNS],
            confidence=raw.confidence,
            evidence=evidence,
        )

        logger.info(
            {
                "msg": "llm_presence: result",
                "data": {
                    "role": role,
                    "contact_ref": contact_ref,
                    "state": result.state,
                    "confidence": result.confidence,
                },
            }
        )

        return result

    except Exception as err:
        logger.error(
            {
                "msg": "llm_presence: failed",
                "err": err,
                "code": "LLM_PRESENCE_FAILED",
                "data": {"role": role, "contact_ref": contact_ref},
            }
        )
        return None
