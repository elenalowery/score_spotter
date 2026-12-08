"""Deviations page: set how far a judge's score may differ from the final score, per score range."""
import streamlit as st

from config import DEVIATION_BANDS
from core.metrics import get_deviation_limits, limit_setting_key
from db.database import get_session, set_setting, data_summary, run_analysis

st.title("📏 Deviations")

st.markdown(
    "A **deviation** is the difference between a judge's score and the final score for the same routine. "
    "How large a deviation is acceptable depends on the final score: the higher the final score, the smaller the "
    "allowed deviation. Set the allowed deviation for each range of the final score below."
)
st.info(
    "**Flags do not make decisions.** A score is marked 🔴 **Red** when its deviation from the final score is "
    "larger than the allowed deviation for the range of the final score, so that you know where to look first. "
    "A flag does not mean that a judge made a mistake. **The reviewer makes the decision.**"
)

user = st.session_state.get("user", {})
can_edit = user.get("role") == "admin"

db = get_session()
try:
    saved = get_deviation_limits(db)
    n_scores = data_summary(db)["scores"]
finally:
    db.close()

DEFAULTS = {key: default for key, _, _, default in DEVIATION_BANDS}


def _same(a: dict, b: dict) -> bool:
    return all(round(a[k], 4) == round(b[k], 4) for k in DEFAULTS)


def _save(limits: dict) -> None:
    db = get_session()
    try:
        for key, value in limits.items():
            set_setting(db, limit_setting_key(key), str(round(float(value), 4)))
    finally:
        db.close()
    for key, value in limits.items():
        st.session_state[f"dev_limit_{key}"] = float(value)
    st.session_state["deviations_pending"] = True  # flags are stored with each score and still use the old values
    st.session_state["deviations_msg"] = (
        "Allowed deviations saved." + (" Re-run the analysis to apply them to all scores." if n_scores else "")
    )


def _rerun() -> None:
    db = get_session()
    try:
        run_analysis(db)  # flags are stored with each score, so they are recalculated
    finally:
        db.close()
    st.cache_data.clear()
    st.session_state["deviations_pending"] = False
    st.session_state["deviations_msg"] = "Analysis completed. All scores were flagged again with the new allowed deviations."


_COLS = [2, 2, 2, 3]  # score range | editable value | default | spacer

with st.container(border=True):
    st.markdown("##### Allowed deviation per score range")
    if not can_edit:
        st.caption("Only admins can change the allowed deviations.")

    h_range, h_value, h_default, _ = st.columns(_COLS)
    h_range.caption("**Score range**")
    h_value.caption("**Allowed deviation**")
    h_default.caption("**Default**")

    new = {}
    for key, label, _, default in DEVIATION_BANDS:
        st.session_state.setdefault(f"dev_limit_{key}", float(saved[key]))
        c_range, c_value, c_default, _ = st.columns(_COLS, vertical_alignment="center")
        c_range.markdown(f"**{label}**")
        new[key] = c_value.number_input(  # fixed pixel width: narrow, but wide enough for the +/- arrows
            f"Allowed deviation for scores {label}", min_value=0.0, max_value=2.0, step=0.05,
            format="%.2f", disabled=not can_edit, key=f"dev_limit_{key}", label_visibility="collapsed",
            width=150,
        )
        c_default.markdown(f"{default:.2f}")

    changed = not _same(new, saved)

    with st.container(horizontal=True):  # each button is as wide as its text, so no label is cut off
        st.button(
            "💾 Save", type="primary", on_click=_save, args=(new,),
            disabled=not (can_edit and changed), width="content",
        )
        st.button(
            "↩️ Reset to defaults", on_click=_save, args=(DEFAULTS,),
            disabled=not (can_edit and (not _same(saved, DEFAULTS) or not _same(new, DEFAULTS))),
            width="content",
        )
        st.button(
            "🔄 Re-run analysis", on_click=_rerun,
            disabled=not (can_edit and n_scores > 0 and st.session_state.get("deviations_pending", False)),
            width="content",
        )
    if "deviations_msg" in st.session_state:
        st.success(st.session_state.pop("deviations_msg"))

st.markdown(
    "- A score is flagged when its deviation is larger than the allowed deviation.\n"
    "- Saving stores the new values. Click **Re-run analysis** to apply them to all loaded competitions."
)
