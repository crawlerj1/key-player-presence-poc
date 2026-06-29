import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.service.loader import (_normalise_calendar, _normalise_crm,
                                _normalise_emails, _normalise_transcripts,
                                load_fixtures)
from app.service.pipeline import run_pipeline

st.set_page_config(
    page_title="Key-Player Presence Signal — CE-KPP-01",
    layout="wide",
)

FIXTURE_FILES = {
    "crm": "crm.json",
    "calendar": "calendar.json",
    "emails": "emails.json",
    "transcripts": "transcripts.json",
}
LABELS = {
    "crm": "CRM",
    "calendar": "Calendar",
    "emails": "Emails",
    "transcripts": "Transcripts",
}


def _load_fixture_texts(fixtures_path: Path) -> dict[str, str | None]:
    try:
        load_fixtures(fixtures_path)
    except (FileNotFoundError, ValueError):
        pass

    texts: dict[str, str | None] = {}
    for key, filename in FIXTURE_FILES.items():
        file_path = fixtures_path / filename
        texts[key] = file_path.read_text() if file_path.exists() else None
    return texts


def _render_result(result) -> None:
    left, right = st.columns([4, 6])

    with left:
        st.subheader("Pipeline Result")
        output_json = result.model_dump_json(indent=2)
        st.code(output_json, language="json")
        st.download_button(
            label="Download result JSON",
            data=output_json,
            file_name=f"{result.deal_id}_result.json",
            mime="application/json",
        )




if "fixtures_path" not in st.session_state:
    st.session_state.fixtures_path = "app/fixtures/demo1"
    st.session_state.fixture_texts = _load_fixture_texts(Path(st.session_state.fixtures_path))

col1, col2, col3 = st.columns(3)
with col1:
    deal_id = st.text_input("Deal ID", value="DEAL-001")
with col2:
    eval_date_str = st.text_input(
        "Evaluation date (ISO 8601)",
        value=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
# with col3:
#     fixtures_path_str = st.text_input("Fixtures directory", value=st.session_state.fixtures_path)
#     if fixtures_path_str != st.session_state.fixtures_path:
#         st.session_state.fixtures_path = fixtures_path_str
#         st.session_state.fixture_texts = _load_fixture_texts(Path(fixtures_path_str))

edited = {}
fixture_cols = st.columns(4)
for col, key in zip(fixture_cols, LABELS):
    with col:
        st.subheader(LABELS[key])
        text = st.session_state.fixture_texts.get(key)
        if text is None:
            st.warning(f"Could not load {FIXTURE_FILES[key]} from path.")
            text = ""
        edited[key] = st.text_area(
            label=LABELS[key], value=text, height=500, label_visibility="collapsed"
        )

_, mid, _ = st.columns([2, 1, 2])
with mid:
    submitted = st.button("Run Pipeline", use_container_width=True)

if submitted:
    parsed = {}
    parse_failed = False
    for key in LABELS:
        try:
            parsed[key] = json.loads(edited[key])
        except json.JSONDecodeError:
            st.error(f"Invalid JSON in {LABELS[key]} block.")
            parse_failed = True

    evaluation_date = None
    if not parse_failed:
        try:
            evaluation_date = datetime.fromisoformat(eval_date_str.replace("Z", "+00:00"))
        except ValueError:
            st.error("Invalid evaluation date format.")
            parse_failed = True

    if not parse_failed:
        result = None
        try:
            normalised_bundle = {
                "crm": _normalise_crm(parsed["crm"]),
                "calendar": _normalise_calendar(parsed["calendar"]),
                "emails": _normalise_emails(parsed["emails"]),
                "transcripts": _normalise_transcripts(parsed["transcripts"]),
            }
            with st.spinner("Running pipeline..."):
                result = asyncio.run(
                    run_pipeline(
                        deal_id=deal_id,
                        input_bundle=normalised_bundle,
                        evaluation_date=evaluation_date,
                    )
                )
        except Exception as err:
            st.error(f"Pipeline failed: {err}")

        if result is not None:
            _render_result(result)
