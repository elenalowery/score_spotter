"""Dashboard 4: Anomaly Explorer."""
import streamlit as st
import pandas as pd

import config
from app.shared import cached_scores_df, sidebar_filters, friendly, number_rows, FLAG_COLORS, FLAG_ICONS
from core.overrides import (
    STATUS_LABELS, LABEL_TO_STATUS, DEFAULT_LABEL, save_override, reset_overrides,
)
from db.database import get_session
from app.figures import fig_anomaly_control_chart, anomaly_records

# Same page layout as the Bias page: content 28px from the sidebar and from the right edge,
# judge selector in the top right corner.
st.markdown(
    """
<style>
.block-container { max-width:none; padding-left:28px; padding-right:28px; padding-top:3.75rem; }
[data-testid="stHeader"] { background:var(--chalk); }
.st-key-an_filter { background:#fff; }
</style>
""",
    unsafe_allow_html=True,
)

df_full = cached_scores_df()
if df_full.empty or df_full["deviation"].isna().all():
    st.title("🔍 Anomaly Explorer")
    st.info("No analyzed data yet. Go to **Manage competition data** to import data and run the analysis.")
    st.stop()

df = sidebar_filters(df_full)

# ---------------------------------------------------------------------------
# Header: title on the left, judge selector in the top right corner.
# Selector labeled "<Event> - <Judge>", e.g. "Floor - A. Sokolov". The columns stack on narrow screens.
# ---------------------------------------------------------------------------
judge_info = (
    df[["judge_id", "judge_name", "apparatus"]]
    .drop_duplicates(subset=["judge_id"])
    .sort_values(["apparatus", "judge_name"])
)
judges_with_data = judge_info["judge_id"].tolist()
judge_name_map = dict(zip(judge_info["judge_id"], judge_info["judge_name"]))
judge_label_map = {
    r.judge_id: f"{r.apparatus} - {r.judge_name}" for r in judge_info.itertuples()
}

c_title, c_filter = st.columns([3, 1], vertical_alignment="bottom")
c_title.title("🔍 Anomaly Explorer")
with c_filter.container(border=True, key="an_filter"):
    sel_judge = st.selectbox(
        "Select Judge",
        judges_with_data,
        format_func=lambda j: judge_label_map.get(j, j),
        filter_mode=None,  # select from the list only; typing is disabled
    )

with st.expander("How are anomalies found?", expanded=True):
    st.markdown(
        "Every score is compared with the final score to get its **deviation**. "
        "We then look for scores that don't fit the judge's own pattern:\n\n"
        "- **Unusual size:** a score is far further from the final score than that judge's other scores usually are.\n"
        "- **Unusual rank:** a judge who is normally the highest (or lowest) on the panel suddenly scores the opposite extreme.\n"
        + ("- **Unusual vs. E-control:** a score is far from the E-control score compared with how that judge normally differs from it.\n" if config.CONTROL_ENABLED else "")
        + "\n"
        "**Review** means worth a second look; **Strong** means very unusual. "
        "A judge needs at least 15 scores before anomalies can be checked."
    )

# ---------------------------------------------------------------------------
# Control chart per judge
# ---------------------------------------------------------------------------
st.subheader("Deviation in Running Order")
st.caption("Red points are unusually far from this judge's norm.")

fig_ctrl = fig_anomaly_control_chart(df, sel_judge, judge_name_map.get(sel_judge, sel_judge))
if fig_ctrl is not None:
    st.plotly_chart(fig_ctrl, use_container_width=True)
    st.caption("🔴 Outside the limits  |  🟠 7 or more scores in a row on the same side of typical  |  🔵 Normal")
else:
    st.info("Insufficient data to build control chart for this judge.")

st.divider()

# ---------------------------------------------------------------------------
# Anomaly table (reviewer can overwrite the status in the table)
# ---------------------------------------------------------------------------
st.subheader("Anomaly Details")

st.caption(f"Showing anomalies for the judge selected above: {judge_label_map.get(sel_judge, sel_judge)}")

user = st.session_state.get("user", {})
can_edit = user.get("role") in ("admin", "reviewer")

if "anomaly_editor_version" not in st.session_state:
    st.session_state["anomaly_editor_version"] = 0
if "anomaly_msg" in st.session_state:
    st.success(st.session_state.pop("anomaly_msg"))

# Show system-flagged scores, plus any score a reviewer has changed (so it can be reset)
anomaly_df = anomaly_records(df, sel_judge)

if anomaly_df.empty:
    st.info("No anomalies detected for this judge.")
else:
    def _status_label(v):
        return STATUS_LABELS.get(v, "—") if pd.notna(v) else "—"

    def _direction_icon(judge_e, final_e):
        if pd.isna(judge_e) or pd.isna(final_e) or judge_e == final_e:
            return ""
        return "🟢 ▲" if judge_e > final_e else "🔴 ▼"

    editor_df = number_rows(pd.DataFrame({
        "View Panel": False,
        "Vs. Final": [_direction_icon(j, f) for j, f in zip(anomaly_df["e_score"], anomaly_df["final_e"])],
        "Anomaly Status": anomaly_df["status_now"],
        "System Status": anomaly_df["system_status"],
        "Reviewer Decision": anomaly_df["decision"],
        "Reviewer Note": anomaly_df["note"],
        "Reviewed By": anomaly_df["override_by"].fillna(""),
        "Judge Country": anomaly_df["judge_country"],
        "Gymnast Country": anomaly_df["gymnast_country"],
        "Gymnast": anomaly_df["gymnast_name"],
        "Apparatus": anomaly_df["apparatus"],
        "Round": anomaly_df["round"],
        "Judge's E Score": anomaly_df["e_score"],
        "Final E Score": anomaly_df["final_e"],
        "Deviation from Final Score": anomaly_df["deviation"],
        "Anomaly Score": anomaly_df["anomaly_z"],
        "Reason": anomaly_df["reason"],
    }))

    st.caption(
        "To overwrite an anomaly, change **Reviewer Decision** (and optionally add a note), then click "
        "**Save changes**. Choose **System default** to reset a row. "
        "Tick **View Panel** to see every judge's score for that performance."
        + ("" if can_edit else " (Your role is read-only.)")
    )
    editor_key = f"anomaly_editor_{sel_judge}_{st.session_state['anomaly_editor_version']}"
    edited = st.data_editor(
        editor_df,
        key=editor_key,
        use_container_width=True,
        disabled=True if not can_edit else [
            c for c in editor_df.columns if c not in ("View Panel", "Reviewer Decision", "Reviewer Note")
        ],
        column_config={
            "View Panel": st.column_config.CheckboxColumn("View Panel", help="Show all judges' scores for this performance"),
            "Vs. Final": st.column_config.TextColumn(
                "Vs. Final", help="🟢 ▲ judge's score was higher than the final score; 🔴 ▼ it was lower",
            ),
            "Reviewer Decision": st.column_config.SelectboxColumn(
                "Reviewer Decision",
                options=[DEFAULT_LABEL] + list(STATUS_LABELS.values()),
                required=True,
                help="Overwrite the system's anomaly status. 'System default' removes the overwrite.",
            ),
            "Reviewer Note": st.column_config.TextColumn("Reviewer Note", max_chars=300),
            "Judge's E Score": st.column_config.NumberColumn(format="%.3f"),
            "Final E Score": st.column_config.NumberColumn(format="%.3f"),
            "Deviation from Final Score": st.column_config.NumberColumn(format="%+.3f"),
            "Anomaly Score": st.column_config.NumberColumn(format="%.1f"),
        },
    )

    # ---- Save / reset --------------------------------------------------------
    btn_save, btn_reset, _ = st.columns([1, 1.4, 4])
    if btn_save.button("💾 Save changes", disabled=not can_edit, type="primary"):
        db = get_session()
        try:
            n_saved = n_reset = 0
            skipped_notes = 0
            for pos in range(len(editor_df)):
                old_dec, new_dec = editor_df["Reviewer Decision"].iloc[pos], edited["Reviewer Decision"].iloc[pos]
                old_note = editor_df["Reviewer Note"].iloc[pos]
                new_note = (edited["Reviewer Note"].iloc[pos] or "").strip()
                if old_dec == new_dec and old_note == new_note:
                    continue
                rec_ = anomaly_df.iloc[pos]
                if new_dec == DEFAULT_LABEL:
                    if old_dec != DEFAULT_LABEL:
                        reset_overrides(db, sel_judge, [rec_["performance_id"]], user)
                        n_reset += 1
                    elif new_note:
                        skipped_notes += 1
                else:
                    save_override(db, rec_["performance_id"], sel_judge, LABEL_TO_STATUS[new_dec], new_note, user)
                    n_saved += 1
        finally:
            db.close()
        if n_saved or n_reset:
            cached_scores_df.clear()
            st.session_state["anomaly_editor_version"] += 1
            msg = f"Saved {n_saved} overwrite(s), reset {n_reset} to system default."
            if skipped_notes:
                msg += f" {skipped_notes} note(s) ignored: choose a Reviewer Decision first."
            st.session_state["anomaly_msg"] = msg
            st.rerun()
        elif skipped_notes:
            st.warning("Notes can only be saved with a Reviewer Decision. Choose a decision first.")
        else:
            st.info("No changes to save.")

    has_overrides = bool(anomaly_df["override_status"].notna().any())
    if btn_reset.button("↩️ Reset all to default", disabled=not (can_edit and has_overrides),
                        help="Remove every reviewer overwrite for this judge"):
        db = get_session()
        try:
            n = reset_overrides(db, sel_judge, anomaly_df["performance_id"].tolist(), user)
        finally:
            db.close()
        cached_scores_df.clear()
        st.session_state["anomaly_editor_version"] += 1
        st.session_state["anomaly_msg"] = f"Reset {n} row(s) to the system default."
        st.rerun()

    st.download_button(
        "⬇️ Download CSV", editor_df.drop(columns=["View Panel"]).to_csv(index=False), "anomalies.csv", "text/csv",
    )

    # -----------------------------------------------------------------------
    # Drill-down: all judges' scores for the row ticked in "View Panel"
    # -----------------------------------------------------------------------
    ticked = [i for i, v in enumerate(edited["View Panel"].tolist()) if v]
    if ticked:
        rec = anomaly_df.iloc[ticked[0]]
        st.divider()
        st.subheader(f"All Judges' Scores: {rec['gymnast_name']}")
        control = rec["control_score"]
        st.caption(
            f"{rec['apparatus']} · {rec['round']} · Final E Score: {rec['final_e']:.3f}"
            + (f" · E-control: {control:.3f}" if pd.notna(control) else "")
            + f" · Highlighted: {rec['judge_name']} (the selected record)"
            + (" · Showing the first ticked row." if len(ticked) > 1 else "")
        )

        panel = (
            df[df["performance_id"] == rec["performance_id"]]
            .sort_values("panel_position")
            .reset_index(drop=True)
        )
        panel["flag_icon"] = panel["flag_level"].map(FLAG_ICONS)
        panel_display = friendly(panel[[
            "panel_position", "judge_name", "judge_country",
            "e_score", "deviation", "flag_icon",
        ]])

        def _highlight(row):
            style = "background-color: #fff3cd; font-weight: bold" if row["Judge"] == rec["judge_name"] else ""
            return [style] * len(row)

        st.dataframe(
            panel_display.style.apply(_highlight, axis=1).format(
                {"Judge's E Score": "{:.3f}", "Deviation from Final Score": "{:+.3f}"}
            ),
            use_container_width=True,
            hide_index=True,
        )
