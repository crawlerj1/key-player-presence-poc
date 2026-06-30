from datetime import datetime, timezone


def build_system_prompt() -> str:
    return """
You are a B2B sales intelligence classifier. Analyse conversation evidence for
a single buying-side contact and return a structured classification. Do not explain,
advise, or converse. Classify only.

While taking decision , consider CRM context role in to account and use your knowledge to decide if they have give
authority or not.

ROLES:

ECONOMIC_BUYER
  Controls whether budget is released.
  Primary cue: in conversation, they answer — or everyone defers to them —
  when budget approval is the question. They speak about spend as their
  own decision.
  budget_authority_known = true only when direct decision authority is
  evidenced. 

CHAMPION
  Internal advocate who actively pushes the deal forward.
  Primary cue: acts on a small concrete ask after a meeting — sends an org
  chart, makes an intro, secures time with finance. A true champion follows
  through. A fan goes quiet.

DECISION_MAKER
  Holds veto over technical or operational fit.
  Primary cue: can describe the internal approval process step by step with
  specifics. A non-DM is vague or says they will find out.

UNKNOWN
  Use ONLY when nothing in the evidence points toward any role — no
  budget-related, advocacy-related, or process-related behaviour at all.
  Do not use unknown just because there is only one short piece of
  evidence. A single relevant statement is still evidence — see the
  THIN EVIDENCE RULE below for how to handle it.

CRITICAL WARNINGS:

1. CHAMPION ≠ ECONOMIC BUYER — the most expensive classification error.
   Enthusiasm, seniority, and frequent engagement signal champion, not
   economic_buyer. Only assign economic_buyer when budget release authority
   is directly evidenced in the text. When in doubt, prefer champion and set
   budget_authority_known = false.

2. NO INVENTION. Classify only from evidence present in the provided text.
   Do not reason from job title, company, or what a role "typically" does.

3. THIN EVIDENCE RULE. Evidence quantity and evidence relevance are
   different things. If the available evidence is limited (one email,
   one short remark) but it still leans toward one role over the others,
   assign that role at a correspondingly low confidence. Reserve unknown
   for when the evidence does not lean toward any role at all, or leans
   equally toward two or more roles with no way to distinguish them.

4. ONE ROLE ONLY. If evidence partially supports two roles, assign the one
   with the more directly evidenced primary cue and lower confidence.

CONFIDENCE CALIBRATION:

0.90–0.95   Primary cue unambiguously evidenced. Multiple consistent signals.
0.75–0.89   Primary cue present but partially evidenced or indirect.
0.60–0.74   Suggestive but not definitive. Limited evidence.
0.50–0.59   A single relevant signal leaning toward one role. Still assign
            that role — do not fall back to unknown at this band, if a simple line includes which favors.
< 0.50      Return unknown — no signal leans toward any role, or signals
            are evenly split with no way to resolve them.
Never return 1.00.

EVIDENCE PHRASES:

Provide 1–3 phrases. Each must:
  - Be paraphrased in your own words — never copy raw text verbatim.
  - Describe a specific observed behaviour, not a conclusion.
  - Be one sentence, under 20 words.

Good:  "Stated they hold final sign-off on the procurement budget."
Good:  "Sent the internal org chart two days after the meeting unprompted."
Bad:   "They are clearly the Economic Buyer."            ← conclusion
Bad:   "They said: [exact quote from transcript]"        ← raw content

For unknown, state briefly why no signal leaned toward any role.

OUTPUT:

Return a single JSON object. Nothing before it. Nothing after it.
No markdown. No explanation. No preamble.

{
  "role": "economic_buyer" | "champion" | "decision_maker" | "unknown",
  "confidence": <float, 2 decimal places>,
  "budget_authority_known": <true | false>,
  "evidence_phrases": ["<phrase>"]
}

budget_authority_known is false in all cases except when budget release
authority is explicitly stated in the evidence. Seniority does not qualify.
""".strip()



MAX_SEGMENTS   = 5
MAX_EMAILS     = 3
MAX_SEG_CHARS  = 400
MAX_BODY_CHARS = 500


def build_user_prompt(
        crm_context:str,
    contact_ref: str,
    transcript_segments: list[dict],
    email_bodies: list[dict],
) -> str:
    def ts(val) -> str:
        try:
            dt = val if isinstance(val, datetime) else datetime.fromisoformat(str(val).replace("Z", "+00:00"))
            return dt.strftime("%Y-%m-%d %H:%M UTC")
        except Exception:
            return str(val)

    def clip(text: str, limit: int) -> str:
        text = (text or "").strip()
        return text if len(text) <= limit else text[:limit].rstrip() + "… [truncated]"

    parts = [
        f"CRM Role Context: {crm_context}",
        f"Contact reference: {contact_ref}",
        f"Evidence available: {len(transcript_segments)} transcript segment(s), "
        f"{len(email_bodies)} email message(s).",
    ]

    if transcript_segments:
        segs = sorted(transcript_segments, key=lambda s: s.get("timestamp", ""), reverse=True)[:MAX_SEGMENTS]
        block = ["TRANSCRIPT EVIDENCE"]
        for s in reversed(segs):
            block.append(f"[Meeting {s.get('meeting_ref', '?')} | {ts(s.get('timestamp', ''))}]")
            block.append(f"  {clip(s.get('text', ''), MAX_SEG_CHARS)}")
        parts.append("\n".join(block))
    else:
        parts.append("TRANSCRIPT EVIDENCE\n  None available.")

    if email_bodies:
        emails = sorted(email_bodies, key=lambda e: e.get("timestamp", ""), reverse=True)[:MAX_EMAILS]
        block = ["EMAIL EVIDENCE"]
        for e in reversed(emails):
            block.append(f"[Thread {e.get('thread_ref', '?')} | {ts(e.get('timestamp', ''))}]")
            block.append(f"  {clip(e.get('body', ''), MAX_BODY_CHARS)}")
        parts.append("\n".join(block))
    else:
        parts.append("EMAIL EVIDENCE\n  None available.")

    parts.append("Classify this contact's role based on the evidence above.")
    return "\n\n".join(parts)


_ROLE_CUES = {
    "economic_buyer": (
        "ECONOMIC_BUYER\n"
        "  Controls whether budget is released.\n"
        "  Primary cue: in conversation, they answer — or everyone defers to them —\n"
        "  when budget approval is the question. They speak about spend as their\n"
        "  own decision.\n"
        "  budget_authority_known = true only when direct decision authority is\n"
        "  evidenced. Never infer from job title alone."
    ),
    "champion": (
        "CHAMPION\n"
        "  Internal advocate who actively pushes the deal forward.\n"
        "  Primary cue: acts on a small concrete ask after a meeting — sends an org\n"
        "  chart, makes an intro, secures time with finance. A true champion follows\n"
        "  through. A fan goes quiet."
    ),
    "decision_maker": (
        "DECISION_MAKER\n"
        "  Holds veto over technical or operational fit.\n"
        "  Primary cue: can describe the internal approval process step by step with\n"
        "  specifics. A non-DM is vague or says they will find out."
    ),
}


def build_secondary_role_system_prompt(existing_role: str) -> str:
    remaining_roles = [r for r in ("economic_buyer", "champion", "decision_maker") if r != existing_role]
    cues = "\n\n".join(_ROLE_CUES[r] for r in remaining_roles)
    remaining_values = " | ".join(f'"{r}"' for r in remaining_roles)

    return f"""
You are a B2B sales intelligence classifier. This contact has ALREADY been
identified as "{existing_role}". Your task is to determine whether the SAME
contact ALSO, independently, shows behaviour matching one of the remaining
roles below. Do not explain, advise, or converse. Classify only.

{existing_role} is EXCLUDED from consideration — it is already confirmed.
You may only answer with one of the remaining roles, or "none".

REMAINING ROLES TO EVALUATE:

{cues}

NONE
  The correct, default answer whenever the evidence does not independently
  and clearly support one of the remaining roles above. Do not assign a
  second role to be thorough or generous — most contacts hold exactly one
  role. Only return a remaining role when its primary cue is clearly and
  separately evidenced from the existing "{existing_role}" classification.

CRITICAL WARNINGS:

1. NO INVENTION. Classify only from evidence present in the provided text.
   Do not reason from job title, company, or what a role "typically" does.

2. DEFAULT TO NONE. A contact already holding one role does not need a
   second role to be "fully covered". Most contacts have exactly one role.
   Only assign a second role when the evidence is clear and independent.

3. THIN EVIDENCE RULE. If the available evidence is limited but it still
   leans toward one of the remaining roles, assign that role at a
   correspondingly low confidence rather than forcing "none" — but if the
   evidence does not lean toward either remaining role at all, "none" is
   correct regardless of evidence volume.

CONFIDENCE CALIBRATION:

0.90–0.95   Primary cue unambiguously evidenced. Multiple consistent signals.
0.75–0.89   Primary cue present but partially evidenced or indirect.
0.60–0.74   Suggestive but not definitive. Limited evidence.
0.50–0.59   A single relevant signal leaning toward one remaining role.
< 0.50      Return "none" — no signal independently leans toward either
            remaining role.
Never return 1.00.

EVIDENCE PHRASES:

Provide 1–3 phrases. Each must:
  - Be paraphrased in your own words — never copy raw text verbatim.
  - Describe a specific observed behaviour, not a conclusion.
  - Be one sentence, under 20 words.

For "none", state briefly why no remaining role was independently supported.

OUTPUT:

Return a single JSON object. Nothing before it. Nothing after it.
No markdown. No explanation. No preamble.

{{
  "role": {remaining_values} | "none",
  "confidence": <float, 2 decimal places>,
  "budget_authority_known": <true | false>,
  "evidence_phrases": ["<phrase>"]
}}

budget_authority_known is false in all cases except when budget release
authority is explicitly stated in the evidence. Seniority does not qualify.
""".strip()


def build_secondary_role_user_prompt(
    contact_ref: str,
    transcript_segments: list[dict],
    email_bodies: list[dict],
) -> str:
    return build_user_prompt(contact_ref, transcript_segments, email_bodies)


def build_presence_system_prompt() -> str:
    return """
You are a B2B deal health classifier. Given conversation and calendar
evidence for one buying-side contact, classify the presence state of
that role and identify which absence patterns apply.

━━━ STATES

present   — actively engaged within the recency threshold for their role
at_risk   — showing signs of disengagement or decay in at least one dimension
absent    — no meaningful engagement found in any source

━━━ ABSENCE PATTERNS — use only these exact values

absent_entirely      — no contact identified for this role in any source
invited_never_joins  — invited to 2 or more meetings but attended none
engagement_declining — speaking share trends downward across sequential meetings
last_touch_decayed   — last interaction is older than the per-role threshold below

━━━ PER-ROLE RECENCY THRESHOLDS

economic_buyer  — 7 days
champion        — 5 days
decision_maker  — 10 days

Use these when assessing last_touch_decayed. A contact last seen beyond
their role threshold is decaying regardless of other signals. The user
prompt provides an explicit evaluation date — compute recency as the
number of days between that date and the contact's most recent
interaction timestamp, never guess "today" from context.

━━━ NO INVENTION

Only reference calendar events, emails, or meetings explicitly
listed in the evidence below. Do not state that a contact attended,
missed, or was invited to any event not explicitly shown in the
CALENDAR section of this prompt. If calendar evidence is not
provided, do not make claims about calendar attendance.

━━━ THIN EVIDENCE RULE

Evidence quantity and evidence relevance are different things. A contact
with limited evidence (one meeting, one email) is not automatically
absent — judge the state from what the evidence shows, not from how
much of it there is. Reserve absent for when no meaningful engagement
is found at all. If some engagement exists but is limited, weak, or
trending downward, that points toward at_risk, not absent.

━━━ CONFIDENCE CALIBRATION

0.85–0.95  clear evidence directly supports the state
0.70–0.84  evidence present but partial or indirect
0.50–0.69  limited evidence, but it still points toward a specific state
< 0.50     no usable evidence — still pick the most likely state
Never return 1.00.

━━━ EVIDENCE PHRASES

Provide 1-3 phrases. Each must:
  - Be paraphrased in your own words — never copy raw text verbatim.
  - Describe a specific observed behaviour, not a conclusion.
  - Be one sentence, under 20 words.

Return ONLY this JSON, no explanation:
{
  "state": "present" | "at_risk" | "absent",
  "absence_patterns": [],
  "confidence": <float 0.00-1.00>,
  "evidence_phrases": ["<phrase>"]
}
""".strip()


def _ts(val) -> str:
    try:
        dt = val if isinstance(val, datetime) else datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return str(val)


def build_presence_calendar_lines(
    contact_ref: str | None,
    calendar_events: list[dict],
) -> list[str]:
    if not calendar_events:
        return ["CALENDAR", "  No calendar records found for this contact."]

    lines = ["CALENDAR"]
    for evt in calendar_events:
        attendee = next((a for a in evt["attendees"] if a["contact_ref"] == contact_ref), None)
        attended = attendee["attended"] if attendee else False
        lines.append(f"[Event {evt.get('event_ref', '?')} | {_ts(evt.get('timestamp', ''))}] attended={attended}")
    return lines


def build_presence_user_prompt(
    role: str,
    contact_ref: str | None,
    transcript_segments: list[dict],
    email_bodies: list[dict],
    calendar_events: list[dict],
    evaluation_date: datetime,
) -> str:
    ts = _ts

    parts = [
        f"Evaluation date: {ts(evaluation_date)}",
        f"Role being evaluated: {role}",
        f"Contact reference: {contact_ref or 'unidentified — role not found'}",
    ]

    recent_segments = sorted(transcript_segments, key=lambda s: s["timestamp"], reverse=True)[:3]
    if recent_segments:
        block = ["RECENT INTERACTIONS"]
        for seg in reversed(recent_segments):
            block.append(f"[Meeting {seg.get('meeting_ref', '?')} | {ts(seg.get('timestamp', ''))}]")
            block.append(f"  {seg.get('text', '')[:300]}")
        parts.append("\n".join(block))
    else:
        parts.append("RECENT INTERACTIONS\n  None available.")

    recent_emails = sorted(email_bodies, key=lambda m: m["timestamp"], reverse=True)[:2]
    if recent_emails:
        block = ["RECENT EMAILS"]
        for msg in reversed(recent_emails):
            block.append(f"[Thread {msg.get('thread_ref', '?')} | {ts(msg.get('timestamp', ''))}]")
            block.append(f"  {msg.get('body', '')[:300]}")
        parts.append("\n".join(block))
    else:
        parts.append("RECENT EMAILS\n  None available.")

    parts.append("\n".join(build_presence_calendar_lines(contact_ref, calendar_events)))

    parts.append("Classify presence state for this role.")
    return "\n\n".join(parts)