import json
from datetime import datetime
from pathlib import Path

from app.logger import logger


def _parse_timestamp(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _apply(record: dict, aliases: dict[str, str]) -> dict:
    for old_key, new_key in aliases.items():
        if old_key in record and new_key not in record:
            record[new_key] = record.pop(old_key)
    return record


def _coerce_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    return bool(value)


def _coerce_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return value


def _read_json(fixtures_path: Path, filename: str) -> dict:
    path = fixtures_path / filename
    if not path.exists():
        logger.error({"msg": "loader: fixture file missing", "data": {"file": filename}})
        raise FileNotFoundError(filename)
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as err:
        logger.error(
            {
                "msg": "loader: invalid JSON",
                "data": {"file": filename, "error": str(err)},
            }
        )
        raise ValueError(filename) from err


def _normalise_crm(raw: dict) -> dict:
    contacts = []
    for contact in raw.get("contacts", []):
        contact = _apply(contact, {"contact_id": "contact_ref", "id": "contact_ref"})
        contact = _apply(contact, {"crm_role": "role", "Role": "role"})

        role = contact.get("role")
        if role:
            contact["role"] = role.strip().lower().replace(" ", "_").replace("-", "_")

        contacts.append(contact)

    return {"deal_id": raw.get("deal_id"), "contacts": contacts}


def _normalise_calendar(raw: dict) -> dict:
    events = []
    for event in raw.get("events", []):
        event = _apply(
            event,
            {
                "event_id": "event_ref",
                "id": "event_ref",
                "organizer": "organizer_ref",
                "participants": "attendees",
                "start_time": "timestamp",
                "datetime": "timestamp",
            },
        )
        event["timestamp"] = _parse_timestamp(event["timestamp"])

        attendees = []
        for attendee in event.get("attendees", []):
            attendee = _apply(
                attendee,
                {
                    "contact_id": "contact_ref",
                    "id": "contact_ref",
                    "rsvp": "rsvp_status",
                    "status": "rsvp_status",
                    "was_present": "attended",
                    "joined": "attended",
                    "present": "attended",
                },
            )
            attendee["attended"] = _coerce_bool(attendee.get("attended"))
            attendees.append(attendee)
        event["attendees"] = attendees

        events.append(event)

    return {"events": events}


def _normalise_emails(raw: dict) -> dict:
    threads = []
    for thread in raw.get("threads", []):
        thread = _apply(thread, {"thread_id": "thread_ref", "id": "thread_ref", "emails": "messages"})

        messages = []
        for message in thread.get("messages", []):
            message = _apply(
                message,
                {
                    "message_id": "message_ref",
                    "id": "message_ref",
                    "from_ref": "sender_ref",
                    "from": "sender_ref",
                    "sender": "sender_ref",
                    "to": "to_refs",
                    "recipients": "to_refs",
                    "cc": "cc_refs",
                    "content": "body",
                    "text": "body",
                    "sent_at": "timestamp",
                    "date": "timestamp",
                },
            )
            message["to_refs"] = _coerce_list(message.get("to_refs"))
            message["cc_refs"] = _coerce_list(message.get("cc_refs"))
            message["timestamp"] = _parse_timestamp(message["timestamp"])
            messages.append(message)
        thread["messages"] = messages

        threads.append(thread)

    return {"threads": threads}


def _normalise_transcripts(raw: dict) -> dict:
    meetings = []
    for meeting in raw.get("meetings", raw.get("calls", raw.get("transcripts", []))):
        meeting = _apply(
            meeting,
            {
                "meeting_id": "meeting_ref",
                "id": "meeting_ref",
                "participants": "attendees",
                "start_time": "timestamp",
                "date": "timestamp",
            },
        )
        meeting["timestamp"] = _parse_timestamp(meeting["timestamp"])

        attendees = meeting.get("attendees", [])
        meeting["attendees"] = [
            (a.get("contact_ref", a.get("id")) if isinstance(a, dict) else a) for a in attendees
        ]

        segments = []
        for segment in meeting.get("segments", []):
            segment = _apply(
                segment,
                {
                    "segment_id": "segment_ref",
                    "id": "segment_ref",
                    "speaker": "speaker_ref",
                    "speaker_id": "speaker_ref",
                    "content": "text",
                    "speech": "text",
                    "duration": "duration_seconds",
                },
            )
            if "duration_ms" in segment and "duration_seconds" not in segment:
                segment["duration_seconds"] = segment.pop("duration_ms") / 1000
            segments.append(segment)
        meeting["segments"] = segments

        meetings.append(meeting)

    return {"meetings": meetings}


def load_fixtures(fixtures_path: Path) -> dict:
    crm = _normalise_crm(_read_json(fixtures_path, "crm.json"))
    calendar = _normalise_calendar(_read_json(fixtures_path, "calendar.json"))
    emails = _normalise_emails(_read_json(fixtures_path, "emails.json"))
    transcripts = _normalise_transcripts(_read_json(fixtures_path, "transcripts.json"))

    bundle = {
        "crm": crm,
        "calendar": calendar,
        "emails": emails,
        "transcripts": transcripts,
    }

    logger.info(
        {
            "msg": "loader: fixtures loaded",
            "data": {
                "deal_id": crm.get("deal_id"),
                "contacts": len(crm["contacts"]),
                "events": len(calendar["events"]),
                "threads": len(emails["threads"]),
                "meetings": len(transcripts["meetings"]),
            },
        }
    )

    return bundle
