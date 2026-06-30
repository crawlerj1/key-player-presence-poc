from datetime import datetime

from app.config import REQUIRED_ROLES, settings
from app.logger import logger
from app.schema import (AbsenceCheckResult, EvidenceEntry, KeyPlayer,
                        KPPResult, LLMPresenceResult, PresenceFinding)
from app.service.combiner import (combine_absence_checks,
                                  compute_presence_confidence)
from app.service.llm_presence import classify_presence


async def assemble_result(
    deal_id: str,
    key_players: list[KeyPlayer],
    absence_results: dict[str, AbsenceCheckResult],
    role_evidence: dict[str, dict],
    evaluation_date: datetime,
) -> KPPResult:
    """
    Builds and returns the final KPPResult.
    Runs the combiner for each required role and builds presence_findings.
    Applies the low-confidence label rule.
    """
    try:
        presence_findings: list[PresenceFinding] = []
        llm_presence_findings: list[LLMPresenceResult] = []

        for role in REQUIRED_ROLES:
            checks = absence_results[role]
            state = combine_absence_checks(checks)
            kp = None
            for k in key_players:
                if k.role == role:
                    kp = k
                    break
            kp_confidence = kp.confidence if kp else None
            confidence = compute_presence_confidence(checks, state, kp_confidence)

            if checks.evidence_refs:
                evidence = list(checks.evidence_refs)
            elif state == "present" and kp is not None:
                evidence = list(kp.evidence)
            else:
                evidence = [
                    EvidenceEntry(
                        source_system="crm",
                        event_ref="none",
                        timestamp=evaluation_date,
                        summary="No CRM role assigned and no behavioural match found in any source.",
                    )
                ]

            firing_patterns = [
                pattern
                for pattern, fired in {
                    "absent_entirely": checks.absent_entirely,
                    "invited_never_joins": checks.invited_never_joins,
                    "engagement_declining": checks.engagement_declining,
                    "last_touch_decayed": checks.last_touch_decayed,
                }.items()
                if fired
            ]

            finding = PresenceFinding(
                role=role,
                state=state,
                absence_patterns=firing_patterns,
                confidence=confidence,
                evidence=evidence,
            )

            if confidence < 0.70:
                for entry in finding.evidence:
                    entry.summary = "[LOW CONFIDENCE] " + entry.summary

            if settings.LLM_PRESENCE_ENABLED:
                evidence_for_role = role_evidence[role]
                llm_result = await classify_presence(
                    role=role,
                    contact_ref=kp.contact_ref if kp else None,
                    transcript_segments=evidence_for_role["transcript_segments"],
                    email_bodies=evidence_for_role["email_bodies"],
                    calendar_events=evidence_for_role["calendar_events"],
                    evaluation_date=evaluation_date,
                )
                if llm_result:
                    llm_presence_findings.append(llm_result)

                logger.info(
                    {
                        "msg": "presence: both paths complete",
                        "data": {
                            "role": role,
                            "rules_state": state,
                            "llm_state": llm_result.state if llm_result else None,
                            "agreement": (llm_result.state == state) if llm_result else None,
                        },
                    }
                )

            presence_findings.append(finding)

        return KPPResult(
            deal_id=deal_id,
            detector="key_player_presence",
            generated_at=evaluation_date,
            model_version=settings.MODEL_VERSION,
            key_players=key_players,
            presence_findings=presence_findings,
            llm_presence_findings=llm_presence_findings,
        )

    except Exception as err:
        logger.error(
            {
                "msg": "assembler: failed",
                "err": err,
                "code": "ASSEMBLER_FAILED",
                "data": {"deal_id": deal_id},
            }
        )
        raise
