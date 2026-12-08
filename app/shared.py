"""Shared sidebar filter helpers and Plotly theme."""
from __future__ import annotations

from typing import Optional

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st

from config import DEVIATION_BANDS
from db.database import get_session
from core.metrics import load_scores_df, get_deviation_limits

# Colorblind-safe flag palette
FLAG_COLORS = {
    "green": "#4caf50",
    "red": "#e53935",
    None: "#9e9e9e",
}

FLAG_ICONS = {
    "green": "✅",
    "red": "🔴",
    None: "—",
}

# User-friendly table headings (data column name → display label)
COLUMN_LABELS = {
    "flag_icon": "Flag",
    "flag_level": "Flag Level",
    "judge_name": "Judge",
    "judge_id": "Judge ID",
    "judge_country": "Judge Country",
    "gymnast_name": "Gymnast",
    "gymnast_country": "Gymnast Country",
    "performance_id": "Performance ID",
    "panel_position": "Panel Position",
    "apparatus": "Apparatus",
    "round": "Round",
    "e_score": "Judge's E Score",
    "final_e": "Final E Score",
    "deviation": "Deviation from Final Score",
    "ctrl_deviation": "Deviation from E-control",
    "anomaly_flag": "Anomaly Status",
    "anomaly_z": "Anomaly Score",
    "reason": "Reason",
    # Home-country bias summary
    "n_own": "Own-Country Scores",
    "n_other": "Other-Country Scores",
    "mean_dev_own": "Avg Deviation (Own Country)",
    "mean_dev_other": "Avg Deviation (Other Countries)",
    "home_bias_index": "Home Bias",
    "ci_lo": "Likely Range: Low",
    "ci_hi": "Likely Range: High",
    "p_value": "Chance This Is Random (p-value)",
    "effect_size": "Size of Effect",
    "n_own_ctrl": "Own-Country Scores (E-control)",
    "home_bias_index_ctrl": "Home Bias (vs E-control)",
    "ci_lo_ctrl": "Likely Range: Low (vs E-control)",
    "ci_hi_ctrl": "Likely Range: High (vs E-control)",
    "p_value_ctrl": "Chance This Is Random (vs E-control)",
}


def friendly(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df with column names replaced by user-friendly headings."""
    return df.rename(columns=COLUMN_LABELS)


def number_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df whose row numbers (index) start at 1 instead of 0."""
    out = df.reset_index(drop=True)
    out.index = range(1, len(out) + 1)
    return out


# Short guide to the analysis pages, shown on the Home page and on Overview.
# Page names match the sidebar labels.
ANALYSIS_GUIDE_MD = """
| Page | What you'll see |
|---|---|
| **Overview** | How judges' scores compare with final scores across the competition |
| **Details** | How an individual judge scored each routine |
| **Anomaly Explorer** | Unusual scores worth a closer look |
| **Bias** | Scoring patterns for gymnasts from a judge's own country |
"""


# Maps gender label → competition_id prefix
_GENDER_COMP = {
    "Men's":   "MWCH2025",
    "Women's": "WWCH2025",
}


@st.cache_data(ttl=60, scope="session")
def cached_scores_df(competition_id: Optional[str] = None) -> pd.DataFrame:
    db = get_session()
    try:
        return load_scores_df(db, competition_id=competition_id)
    finally:
        db.close()


@st.cache_data(ttl=60, scope="session")
def get_competition_list() -> list[str]:
    from db.database import get_session
    from db.models import Competition
    db = get_session()
    try:
        return [c.competition_id for c in db.query(Competition).order_by(Competition.date.desc()).all()]
    finally:
        db.close()


def sidebar_filters(df: pd.DataFrame) -> pd.DataFrame:
    """Return the DataFrame for the competition chosen on the Home page, and store the flag limits."""
    available_genders = [g for g, cid in _GENDER_COMP.items() if cid in df["competition_id"].values]
    if not available_genders:
        available_genders = list(_GENDER_COMP.keys())

    sel_gender = st.session_state.get("selected_gender")
    if sel_gender not in available_genders:
        sel_gender = available_genders[0]

    comp_id = _GENDER_COMP.get(sel_gender)
    if comp_id:
        df = df[df["competition_id"] == comp_id]

    # Allowed deviations are set on the Deviations page and stored in the database
    db = get_session()
    try:
        st.session_state["deviation_limits"] = get_deviation_limits(db)
    finally:
        db.close()

    return df


def show_deviation_limits() -> None:
    """Small, non-editable section with the allowed deviation for each score range (set on the Deviations page)."""
    db = get_session()
    try:
        limits = get_deviation_limits(db)
    finally:
        db.close()
    # Only fixed labels from config and formatted numbers go into this HTML, no user input
    cells = "".join(
        f"<div><div style='font-size:0.75rem;opacity:0.7;'>{label}</div>"
        f"<div style='font-size:1rem;font-weight:600;'>{limits[key]:.2f}</div></div>"
        for key, label, _, _ in DEVIATION_BANDS
    )
    with st.container(border=True):
        st.markdown(
            "<div style='font-size:0.8rem;font-weight:600;margin-bottom:0.4rem;'>Current deviation settings</div>"
            f"<div style='display:flex;flex-wrap:wrap;gap:0.5rem 2.5rem;'>{cells}</div>",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Scratchpad: judge names to look up. Kept in the browser session (cleared on reload).
# Use these as on_click callbacks: the sidebar is drawn before the page, so only a callback
# (which runs before the script reruns) makes it show the change straight away.
# ---------------------------------------------------------------------------
SCRATCHPAD_KEY = "scratchpad"


def scratchpad() -> list[str]:
    return st.session_state.setdefault(SCRATCHPAD_KEY, [])


def add_to_scratchpad(name: str) -> None:
    if name not in scratchpad():
        scratchpad().append(name)


def remove_from_scratchpad(name: str) -> None:
    st.session_state[SCRATCHPAD_KEY] = [n for n in scratchpad() if n != name]


def show_scratchpad() -> None:
    """Sidebar section: the saved judge names, each with a delete button."""
    st.markdown("**Scratchpad**")
    names = scratchpad()
    if not names:
        st.caption("No names yet. Use ➕ under a judge in the Flag Counts per Judge chart on Overview.")
    for name in names:
        c_name, c_del = st.columns([5, 1], vertical_alignment="center")
        c_name.markdown(name)
        c_del.button(
            "✕", key=f"sp_del_{name}", type="tertiary", help=f"Remove {name}",
            on_click=remove_from_scratchpad, args=(name,),
        )

