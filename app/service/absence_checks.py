from datetime import datetime

from app.config import RECENCY_THRESHOLDS
from app.logger import logger
from app.schema import AbsenceCheckResult, EvidenceEntry


def _check_absent_entirely(contact_ref: str | None, role: str, identified_roles: set[str]) -> bool:
    return contact_ref is None and role not in identified_roles


def _check_invited_never_joins(contact_ref: str, calendar_events: list[dict]) -> bool:
    qualifying_events = []
    for event in calendar_events:
        for attendee in event.get("attendees", []):
            if attendee.get("contact_ref") == contact_ref and attendee.get("rsvp_status") in (
                "accepted",
                "pending",
            ):
                qualifying_events.append(attendee)

    if len(qualifying_events) < 2:
        return False

    for attendee in qualifying_events:
        if attendee.get("attended", False):
            return False

    return True


def _compute_speaking_time_trend(contact_ref, transcripts):
    sorted_meetings = sorted(transcripts, key=lambda m: m["timestamp"])
    trend = []

    for meeting in sorted_meetings:
        total_duration = 0
        contact_duration = 0

        for segment in meeting.get("segments", []):
            duration = segment.get("duration_seconds", 0)
            total_duration += duration

            if segment.get("speaker_ref") == contact_ref:
                contact_duration += duration

        if total_duration > 0:
            speaking_share = contact_duration / total_duration
        else:
            speaking_share = 0.0

        trend.append(speaking_share)

    return trend


def _check_engagement_declining(speaking_time_trend: list[float]) -> bool:
    if len(speaking_time_trend) < 3:
        return False
    return speaking_time_trend[-1] < speaking_time_trend[0]


def _find_last_touch_date(
    contact_ref: str,
    email_threads: list[dict],
    calendar_events: list[dict],
    transcripts: list[dict],
) -> datetime | None:
    timestamps: list[datetime] = []

    for thread in email_threads:
        for message in thread.get("messages", []):
            if message.get("sender_ref") == contact_ref and message.get("timestamp") is not None:
                timestamps.append(message["timestamp"])

    for event in calendar_events:
        for attendee in event.get("attendees", []):
            if (
                attendee.get("contact_ref") == contact_ref
                and attendee.get("attended", False)
                and event.get("timestamp") is not None
            ):
                timestamps.append(event["timestamp"])

    for meeting in transcripts:
        for segment in meeting.get("segments", []):
            if segment.get("speaker_ref") == contact_ref and meeting.get("timestamp") is not None:
                timestamps.append(meeting["timestamp"])

    return max(timestamps) if timestamps else None


def _check_last_touch_decayed(
    last_touch_date: datetime | None, role: str, evaluation_date: datetime
) -> bool:
    if last_touch_date is None:
        return True
    threshold = RECENCY_THRESHOLDS[role]
    return (evaluation_date - last_touch_date).days > threshold


def run_absence_checks(
    role: str,
    contact_ref: str | None,
    crm_contacts: list[dict],
    calendar_events: list[dict],
    email_threads: list[dict],
    transcripts: list[dict],
    identified_roles: set[str],
    evaluation_date: datetime,
) -> AbsenceCheckResult:
    """
    Runs all four absence pattern checks for one role.
    Pure math and date logic — no LLM.
    """
    try:
        absent_entirely = _check_absent_entirely(contact_ref, role, identified_roles)

        if contact_ref is None:
            result = AbsenceCheckResult(
                contact_ref=None,
                absent_entirely=absent_entirely,
                invited_never_joins=False,
                engagement_declining=False,
                last_touch_decayed=False,
                last_touch_date=None,
                speaking_time_trend=[],
                evidence_refs=(
                    [
                        EvidenceEntry(
                            source_system="crm",
                            event_ref="none",
                            timestamp=evaluation_date,
                            summary="No CRM role assigned and no behavioural match found in any source.",
                        )
                    ]
                    if absent_entirely
                    else []
                ),
            )
            logger.info(
                {
                    "msg": "absence_checks: complete",
                    "data": {
                        "role": role,
                        "contact_ref": contact_ref,
                        "absent_entirely": result.absent_entirely,
                        "invited_never_joins": result.invited_never_joins,
                        "engagement_declining": result.engagement_declining,
                        "last_touch_decayed": result.last_touch_decayed,
                        "days_since_touch": None,
                    },
                }
            )
            return result

        invited_never_joins = _check_invited_never_joins(contact_ref, calendar_events)
        speaking_time_trend = _compute_speaking_time_trend(contact_ref, transcripts)
        engagement_declining = _check_engagement_declining(speaking_time_trend)
        last_touch_date = _find_last_touch_date(
            contact_ref, email_threads, calendar_events, transcripts
        )
        last_touch_decayed = _check_last_touch_decayed(last_touch_date, role, evaluation_date)

        evidence_refs: list[EvidenceEntry] = []

        if invited_never_joins:
            evidence_refs.append(
                EvidenceEntry(
                    source_system="calendar",
                    event_ref=f"contact-{contact_ref}-invited-never-joins",
                    timestamp=evaluation_date,
                    summary="Contact was invited to multiple meetings but attended none.",
                )
            )

        if engagement_declining:
            evidence_refs.append(
                EvidenceEntry(
                    source_system="transcript",
                    event_ref=f"contact-{contact_ref}-engagement-declining",
                    timestamp=evaluation_date,
                    summary=(
                        f"Speaking share dropped from {speaking_time_trend[0]:.0%} to "
                        f"{speaking_time_trend[-1]:.0%} across meetings."
                    ),
                )
            )

        if last_touch_decayed:
            threshold = RECENCY_THRESHOLDS[role]
            if last_touch_date is None:
                summary = "No recorded contact found for this role."
            else:
                days = (evaluation_date - last_touch_date).days
                summary = f"Last contact was {days} days ago, beyond the {threshold}-day threshold."
            evidence_refs.append(
                EvidenceEntry(
                    source_system="email",
                    event_ref=f"contact-{contact_ref}-last-touch-decayed",
                    timestamp=last_touch_date or evaluation_date,
                    summary=summary,
                )
            )

        result = AbsenceCheckResult(
            contact_ref=contact_ref,
            absent_entirely=absent_entirely,
            invited_never_joins=invited_never_joins,
            engagement_declining=engagement_declining,
            last_touch_decayed=last_touch_decayed,
            last_touch_date=last_touch_date,
            speaking_time_trend=speaking_time_trend,
            evidence_refs=evidence_refs,
        )

        logger.info(
            {
                "msg": "absence_checks: complete",
                "data": {
                    "role": role,
                    "contact_ref": contact_ref,
                    "absent_entirely": result.absent_entirely,
                    "invited_never_joins": result.invited_never_joins,
                    "engagement_declining": result.engagement_declining,
                    "last_touch_decayed": result.last_touch_decayed,
                    "days_since_touch": (
                        (evaluation_date - last_touch_date).days
                        if last_touch_date is not None
                        else None
                    ),
                },
            }
        )

        return result

    except Exception as err:
        logger.error(
            {
                "msg": "absence_checks: failed",
                "err_type": type(err).__name__,
                "err_message": str(err),
                "code": "ABSENCE_CHECKS_FAILED",
                "data": {"role": role, "contact_ref": contact_ref},
            }
        )
        return AbsenceCheckResult(
            contact_ref=contact_ref,
            absent_entirely=_check_absent_entirely(contact_ref, role, identified_roles),
            invited_never_joins=False,
            engagement_declining=False,
            last_touch_decayed=False,
            last_touch_date=None,
            speaking_time_trend=[],
            evidence_refs=[],
        )
