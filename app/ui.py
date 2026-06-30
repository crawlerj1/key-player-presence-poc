import asyncio
import json
import sys
from datetime import datetime, time, timezone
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
    page_icon="🔑",
    layout="wide",
)

st.title("🔑 Key-Player Presence Signal")
st.caption("CE-KPP-01 — identify key buying-side roles and detect presence/absence signals across a deal.")
st.divider()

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
    st.success(f"✅ Pipeline run complete for **{result.deal_id}**")
    st.subheader("📊 Pipeline result")
    output_json = result.model_dump_json(indent=2)
    st.download_button(
        label="⬇️ Download result JSON",
        data=output_json,
        file_name=f"{result.deal_id}_result.json",
        mime="application/json",
    )
    st.code(output_json, language="json")




if "fixtures_path" not in st.session_state:
    st.session_state.fixtures_path = "app/fixtures/demo1"
    st.session_state.fixture_texts = _load_fixture_texts(Path(st.session_state.fixtures_path))

st.subheader("📋 Deal setup")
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

with st.expander("⏱️ Time window (optional)", expanded=False):
    window_col1, window_col2, window_col3 = st.columns([2, 2, 1])
    with window_col1:
        window_start_date = st.date_input("Window start", value=None)
    with window_col2:
        window_end_date = st.date_input("Window end", value=None)
    with window_col3:
        st.write("")
        st.write("")
        apply_window = st.checkbox("Apply time window", value=False)

st.divider()
st.subheader("📂 Fixture data")
edited = {}
fixture_icons = {"crm": "🏢", "calendar": "📅", "emails": "✉️", "transcripts": "🗣️"}
fixture_cols = st.columns(4)
for col, key in zip(fixture_cols, LABELS):
    with col:
        st.markdown(f"**{fixture_icons[key]} {LABELS[key]}**")
        text = st.session_state.fixture_texts.get(key)
        if text is None:
            st.warning(f"Could not load {FIXTURE_FILES[key]} from path.")
            text = ""
        edited[key] = st.text_area(
            label=LABELS[key], value=text, height=480, label_visibility="collapsed"
        )

st.divider()

if "pipeline_running" not in st.session_state:
    st.session_state.pipeline_running = False
if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "last_window" not in st.session_state:
    st.session_state.last_window = None
if "last_errors" not in st.session_state:
    st.session_state.last_errors = []

_, mid, _ = st.columns([2, 1, 2])
with mid:
    submitted = st.button(
        "⏳ Running..." if st.session_state.pipeline_running else "▶️ Run Pipeline",
        use_container_width=True,
        type="primary",
        disabled=st.session_state.pipeline_running,
    )

if submitted:
    st.session_state.pipeline_running = True
    st.session_state.last_result = None
    st.session_state.last_errors = []
    st.rerun()

if st.session_state.pipeline_running:
    errors: list[str] = []
    try:
        parsed = {}
        for key in LABELS:
            try:
                parsed[key] = json.loads(edited[key])
            except json.JSONDecodeError:
                errors.append(f"Invalid JSON in {LABELS[key]} block.")

        evaluation_date = None
        if not errors:
            try:
                evaluation_date = datetime.fromisoformat(eval_date_str.replace("Z", "+00:00"))
            except ValueError:
                errors.append("Invalid evaluation date format.")

        window = None
        if not errors and apply_window:
            if window_start_date is None or window_end_date is None:
                errors.append('Select both a window start and end date, or uncheck "Apply time window".')
            elif window_end_date < window_start_date:
                errors.append("Window end must not be before window start.")
            else:
                window = {
                    "start": datetime.combine(window_start_date, time.min, tzinfo=timezone.utc),
                    "end": datetime.combine(window_end_date, time.max, tzinfo=timezone.utc),
                }

        if not errors:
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
                            window=window,
                        )
                    )
            except Exception as err:
                errors.append(f"Pipeline failed: {err}")

            if result is not None:
                st.session_state.last_result = result
                st.session_state.last_window = window
    finally:
        st.session_state.last_errors = errors
        st.session_state.pipeline_running = False
        st.rerun()

for error_message in st.session_state.last_errors:
    st.error(error_message)

if st.session_state.last_result is not None:
    if st.session_state.last_window:
        w = st.session_state.last_window
        st.caption(f"Evaluated window: {w['start'].date()} to {w['end'].date()}")
    else:
        st.caption("Evaluated full deal history (no time window applied)")
    _render_result(st.session_state.last_result)
