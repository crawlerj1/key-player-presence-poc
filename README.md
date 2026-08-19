# Key-Player Presence Signal (KPP) — POC

A proof-of-concept detector that looks at a sales deal's CRM data, calendar
invites, emails, and call transcripts and answers two questions for each
required stakeholder role (`economic_buyer`, `champion`, `decision_maker`):

1. **Who holds this role?** — identified from the CRM record if assigned,
   or inferred from behavioural evidence (meeting talk time, sent emails)
   via an LLM classifier when the CRM has no assignment.
2. **Is that person still engaged, at risk, or absent?** — derived from
   deterministic signals (missed meetings, declining speaking share, stale
   last-touch date) and cross-checked with an LLM presence assessment.

The output is a single `KPPResult` JSON document per deal: the identified
key players (with evidence and confidence) and a presence finding per role
(state, firing absence patterns, confidence, evidence).

## How it works

```
fixtures (crm/calendar/emails/transcripts JSON)
  -> loader        normalises varying field names into one canonical shape
  -> crm_check      role assignments already in the CRM (authoritative)
  -> cc_trap        filters out contacts who are only ever CC'd (no real relationship)
  -> llm_classifier  infers a role from transcript/email evidence when CRM has none
  -> llm_secondary_classifier  checks CRM-assigned contacts for a second, independent role
  -> absence_checks  deterministic signals: missed meetings, declining talk time, stale contact
  -> llm_presence    LLM cross-check of the presence signal per role
  -> assembler       combines everything into per-role state + confidence
  -> KPPResult JSON  written to app/output/<deal-id>_result.json
```

See [PIPELINE_TRACE.md](PIPELINE_TRACE.md) for a full step-by-step trace of
one run, including exact function inputs/outputs.

Only one LLM provider call site exists per classifier stage
(`app/helpers/baseService.py`), supporting Anthropic, OpenAI, or Gemini via
`LLM_PROVIDER` in `.env`. Logging is evidence-safe throughout — only counts,
refs, roles, and booleans are logged, never raw email/transcript content.

## Setup

1. Clone the repo.
2. `uv sync`
3. Create a `.env` file with at least:
   ```
   LLM_PROVIDER=anthropic
   LLM_MODEL=<model id>
   LLM_API_KEY=<key>
   ```

## Running

From the terminal:

```
uv run python -m app.main --deal-id DEAL-001 --fixtures app/fixtures/demo1
```

Optional flags: `--date` (ISO evaluation date, defaults to now),
`--out` (output path), `--window-start` / `--window-end` (evidence window).

Or via the Streamlit UI:

```
streamlit run app/ui.py
```

Sample fixture bundles live under `app/fixtures/` (`demo1`, `demo201`–`demo205`).
