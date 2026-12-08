"""Main Streamlit entry point for ScoreSpotter."""
import sys
import os

# Ensure the score_spotter package root is on the path regardless of working directory
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import streamlit as st

import os
from app.theme import apply_theme, wordmark_html
from app.shared import show_scratchpad
from db.database import (
    init_db, get_session, rebuild_metrics, get_setting, refresh_stale_flags, SAMPLE_AUTOLOAD_KEY,
)

# Initialise database on first run
init_db()

# Auto-load sample data for any competition not yet in the database
_SAMPLE_FILES = [
    "sample_mens_wch2025.csv",
    "sample_womens_wch2025.csv",
]

def _auto_load_sample():
    import config
    from db.models import Competition
    from db.importer import import_csv, import_control_csv
    from core.anomalies import compute_anomalies

    db = get_session()
    try:
        if get_setting(db, SAMPLE_AUTOLOAD_KEY) == "off":
            return  # data was cleared on purpose; do not reload the bundled samples
        existing_ids = {c.competition_id for c in db.query(Competition).all()}
        loaded_any = False
        for filename in _SAMPLE_FILES:
            sample_path = os.path.join(_ROOT, "data", filename)
            if not os.path.exists(sample_path):
                continue
            # Peek at the competition_id in the first data row
            with open(sample_path, "r") as f:
                header = f.readline()
                first_row = f.readline()
            if not first_row:
                continue
            comp_id = first_row.split(",")[0].strip()
            if comp_id in existing_ids:
                continue  # already loaded
            with open(sample_path, "rb") as f:
                file_bytes = f.read()
            import_csv(file_bytes, filename, db)
            # The sample's E-control scores come in their own file, loaded together with the scores
            control_name = filename.replace(".csv", "_control.csv")
            control_path = os.path.join(_ROOT, "data", control_name)
            if config.CONTROL_ENABLED and os.path.exists(control_path):
                with open(control_path, "rb") as f:
                    import_control_csv(f.read(), control_name, db)
            loaded_any = True
        if loaded_any:
            rebuild_metrics(db)
            compute_anomalies(db)
    finally:
        db.close()

_auto_load_sample()

_db = get_session()
try:
    refresh_stale_flags(_db)  # databases from before the per-range allowed deviations still hold yellow flags
finally:
    _db.close()

st.set_page_config(
    page_title="ScoreSpotter",
    page_icon="🤸",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Simple role-based session gate
if "user" not in st.session_state:
    st.session_state["user"] = {"name": "Demo User", "role": "admin", "id": None}

pages = {
    "🏠 Home": "app/landing_page.py",
    "📊 Overview": "app/page_overview.py",
    "👤 Details": "app/page_details.py",
    "🔍 Anomaly Explorer": "app/page_anomalies.py",
    "🏳️ Bias": "app/page_bias.py",
    "🗂️ Manage competition data": "app/page_import.py",
    "📏 Deviations": "app/page_deviations.py",
    "🎯 E-control": "app/page_control.py",
    "📄 Reports": "app/page_reports.py",
    "❓ FAQ": "app/page_faq.py",
}

# Sidebar navigation sections: (section title, pages in that section)
NAV_SECTIONS = [
    ("Analysis", ["📊 Overview", "👤 Details", "🔍 Anomaly Explorer", "🏳️ Bias"]),
    ("Share results", ["📄 Reports"]),
    ("Configure", ["🗂️ Manage competition data", "📏 Deviations", "🎯 E-control"]),
    ("Documentation", ["❓ FAQ"]),
]


def _go_to(page: str) -> None:
    st.session_state["nav"] = page


def _on_section_pick(section: str) -> None:
    st.session_state["nav"] = st.session_state[f"nav_{section}"]

HOME = "🏠 Home"

# Apply a navigation request made by a page (must be set before the widget is created)
if "nav_target" in st.session_state:
    st.session_state["nav"] = st.session_state.pop("nav_target")

# Every page with side navigation (not Home) gets its title at the same height as the pages that have
# a selector in the top right corner. Those pages set their own, smaller padding-top (3.75rem), because
# their title is bottom-aligned next to the selector's label, which adds the remaining 1rem.
apply_theme(content_top=None if st.session_state.get("nav", HOME) == HOME else "4.75rem")

if st.session_state.get("nav", HOME) == HOME:
    # Home page: no side navigation at all
    choice = HOME
    st.markdown(
        "<style>[data-testid='stSidebar'], [data-testid='stSidebarCollapsedControl'],"
        " [data-testid='collapsedControl'] {display: none;}</style>",
        unsafe_allow_html=True,
    )
else:
    with st.sidebar:
        st.markdown(wordmark_html(), unsafe_allow_html=True)
        st.caption(f"Logged in as **{st.session_state['user']['name']}** ({st.session_state['user']['role']})")
        st.divider()
        st.button("🏠 Home", on_click=_go_to, args=(HOME,), use_container_width=True)
        choice = st.session_state["nav"]
        for section, options in NAV_SECTIONS:
            st.markdown(f"**{section}**")
            # One radio per section; only the section holding the current page shows a selection
            st.session_state[f"nav_{section}"] = choice if choice in options else None
            st.radio(
                section,
                options,
                index=None,
                key=f"nav_{section}",
                on_change=_on_section_pick,
                args=(section,),
                label_visibility="collapsed",
            )
        show_scratchpad()
        st.divider()
        st.caption("v1.0.0 · Gymnastics E-Score Analysis")

page_file = pages[choice]
with open(os.path.join(_ROOT, page_file)) as f:
    exec(
        compile(f.read(), page_file, "exec"),
        {"__name__": "__main__", "__file__": os.path.join(_ROOT, page_file)},
    )
