from datetime import datetime

from app.config import REQUIRED_ROLES, settings
from app.logger import logger
from app.schema import AbsenceCheckResult, EvidenceEntry, KeyPlayer, KPPResult, PresenceFinding
from app.service.combiner import combine_absence_checks, compute_presence_confidence


def assemble_result(
    deal_id: str,
    key_players: list[KeyPlayer],
    absence_results: dict[str, AbsenceCheckResult],
    evaluation_date: datetime,
) -> KPPResult:
    """
    Builds and returns the final KPPResult.
    Runs the combiner for each required role and builds presence_findings.
    Applies the low-confidence label rule.
    """
    try:
        presence_findings: list[PresenceFinding] = []

        for role in REQUIRED_ROLES:
            checks = absence_results[role]
            state = combine_absence_checks(checks)
            kp = next((k for k in key_players if k.role == role), None)
            kp_confidence = kp.confidence if kp else None
            confidence = compute_presence_confidence(checks, state, kp_confidence)

            evidence = (
                list(checks.evidence_refs)
                if checks.evidence_refs
                else [
                    EvidenceEntry(
                        source_system="crm",
                        event_ref="none",
                        timestamp=evaluation_date,
                        summary="No evidence found for this role.",
                    )
                ]
            )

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
                finding.evidence[0].summary = "[LOW CONFIDENCE] " + finding.evidence[0].summary

            presence_findings.append(finding)

        return KPPResult(
            deal_id=deal_id,
            detector="key_player_presence",
            generated_at=evaluation_date,
            model_version=settings.MODEL_VERSION,
            key_players=key_players,
            presence_findings=presence_findings,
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
