from app.schema import AbsenceCheckResult, StateEnum


def combine_absence_checks(checks: AbsenceCheckResult) -> StateEnum:
    """
    Maps the four boolean checks to a single presence state.

    1. absent_entirely -> "absent"
    2. any of (invited_never_joins, engagement_declining, last_touch_decayed) -> "at_risk"
    3. else -> "present"

    This rule treats any single decay signal as sufficient to flag at_risk —
    conservative, since missing a decaying stakeholder costs more than a false alarm.
    """
    if checks.absent_entirely:
        return "absent"

    if checks.invited_never_joins or checks.engagement_declining or checks.last_touch_decayed:
        return "at_risk"

    return "present"


def compute_presence_confidence(
    checks: AbsenceCheckResult,
    state: StateEnum,
    key_player_confidence: float | None,
) -> float:
    if state == "absent":
        return 0.90

    if state == "present":
        return key_player_confidence if key_player_confidence is not None else 0.80

    fired = [
        checks.invited_never_joins,
        checks.engagement_declining,
        checks.last_touch_decayed,
    ].count(True)

    confidence = 0.75 + 0.05 * max(fired - 1, 0)
    return min(confidence, 0.92)
