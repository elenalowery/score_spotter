"""Dashboard 1: Competition Overview."""
import streamlit as st
import pandas as pd

from app.shared import (
    add_to_scratchpad, cached_scores_df, scratchpad, show_deviation_limits, sidebar_filters,
)
from app.figures import (
    fig_flag_counts, fig_score_distribution, heatmap_pivot, fig_heatmap, overview_flagged_table,
)
from db.database import get_session
from db.models import Competition

# Page layout (this page only): content 28px from the sidebar and from the right edge, compact metric cards,
# and a white panel around the flag chart
st.markdown(
    """
<style>
.block-container { max-width:none; padding-left:28px; padding-right:28px; padding-top:calc(3.75rem - 11px); }
[data-testid="stHeader"] { background:var(--chalk); }
.st-key-ov_header h1 { padding:0; }
.st-key-ov_filter { background:#fff; }
.st-key-ov_metrics [data-testid="stMetricValue"] { font-size:1.6rem; }
.st-key-ov_metrics [data-testid="stMetric"] { min-height:7.5rem; }
.st-key-ov_metrics [data-testid="stMetric"], .st-key-ov_flag_panel, .st-key-ov_score_panel { background:#fff; }
.st-key-ov_flag_panel h3, .st-key-ov_score_panel h3 { padding:0; }
/* Row of "add to scratchpad" buttons under the flag chart: same side margins as the plot area (70px / 10px) */
.st-key-ov_flag_add { padding:0 10px 0 70px; }
</style>
""",
    unsafe_allow_html=True,
)

df_full = cached_scores_df()

if df_full.empty or df_full["deviation"].isna().all():
    st.title("📊 Competition Overview")
    st.info("No analyzed data yet. Go to **Manage competition data** to import data and run the analysis.")
    st.stop()

df = sidebar_filters(df_full)

# Competition name for the header (shown only when the competition has one)
_db = get_session()
try:
    _comp = _db.get(Competition, df["competition_id"].iloc[0]) if not df.empty else None
    comp_name = _comp.name if _comp and _comp.name else None
finally:
    _db.close()

# ---------------------------------------------------------------------------
# Header: title (and competition name) on the left, Apparatus filter on the right.
# The columns stack on narrow screens.
# ---------------------------------------------------------------------------
all_apparatus = sorted(df["apparatus"].dropna().unique().tolist())
with st.container(key="ov_header"):
    c_title, c_filter = st.columns([3, 1], vertical_alignment="bottom")
    c_title.title("📊 Competition Overview")
    if comp_name:
        c_title.caption(comp_name)
    with c_filter.container(border=True, key="ov_filter"):
        sel_apparatus = st.selectbox(
            "Apparatus",
            options=all_apparatus,
            key="overview_apparatus",
            filter_mode=None,  # select from the list only; typing is disabled
        )
    df = df[df["apparatus"] == sel_apparatus]
    pct_ctrl = df["control_score"].notna().mean() if len(df) else 0
    c_filter.caption("E-control: off" if not pct_ctrl else f"E-control: {pct_ctrl * 100:.0f}% coverage")

# ---------------------------------------------------------------------------
# Summary: four compact metrics in one row
# ---------------------------------------------------------------------------
n_scores = len(df)
n_red = int((df["flag_level"] == "red").sum())
n_anomaly = int(df["anomaly_flag"].isin(["review", "strong"]).sum())
with st.container(key="ov_metrics"):
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Routines", str(df["performance_id"].nunique()), border=True)
    m2.metric("Scores", str(n_scores), border=True)
    m3.metric(
        "🔴 Red flags", str(n_red), border=True, delta_color="off", delta_arrow="off",
        delta=f"{n_red / n_scores * 100:.1f}% of scores" if n_scores else None,
    )
    m4.metric("🔍 Anomalies", str(n_anomaly), border=True)

# ---------------------------------------------------------------------------
# Deviation settings used for the flags (read-only), above the charts
# ---------------------------------------------------------------------------
show_deviation_limits()

# ---------------------------------------------------------------------------
# Two white panels side by side: Flag Counts per Judge (left) and Scores per Score Range (right).
# Both charts get the same height and top margin so that the plots line up.
# ---------------------------------------------------------------------------
CHART_HEIGHT = 340
col_flags, col_ranges = st.columns(2)

with col_flags:
    with st.container(border=True, key="ov_flag_panel"):
        st.subheader("Flag Counts per Judge")

        fig_flags = fig_flag_counts(df)
        if fig_flags is not None:
            # Legend above the plot, inside the panel; little blank space above the plot
            fig_flags.update_layout(
                height=CHART_HEIGHT,
                margin=dict(t=30, b=10, l=70, r=10),
                legend=dict(title_text="", orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1),
            )
            fig_flags.update_yaxes(automargin=False)  # fixed plot area, so the buttons below line up
            st.plotly_chart(fig_flags, use_container_width=True)

            # One popup menu per judge, under that judge's bar (same order as the chart: sorted by name)
            flag_judges = sorted(df["judge_name"].dropna().unique().tolist())
            with st.container(key="ov_flag_add"):
                for col, name in zip(st.columns(len(flag_judges), gap="xxsmall"), flag_judges):
                    with col, st.popover("➕", help=f"Scratchpad: {name}", width="stretch"):
                        if name in scratchpad():
                            st.caption(f"{name} is in the scratchpad.")
                        else:
                            st.button(
                                f"Add {name} to scratchpad", key=f"sp_add_{name}",
                                on_click=add_to_scratchpad, args=(name,),
                            )

with col_ranges:
    with st.container(border=True, key="ov_score_panel"):
        st.subheader("Scores per Score Range")

        fig_ranges = fig_score_distribution(df)
        fig_ranges.update_layout(height=CHART_HEIGHT, margin=dict(t=30, b=10))
        st.plotly_chart(fig_ranges, use_container_width=True)

# ---------------------------------------------------------------------------
# Heatmap: gymnast (rows) × judge (columns), color = signed deviation
# ---------------------------------------------------------------------------
st.subheader("Deviation Heatmap")

def _swatch(color: str) -> str:
    return (
        f"<span style='display:inline-block;width:0.9em;height:0.9em;border-radius:2px;"
        f"background:{color};margin-right:0.4em;vertical-align:middle;'></span>"
    )


# One section, two columns: round and judge selection on the left, explanation on the right
all_judge_names = sorted(df["judge_name"].dropna().unique().tolist())
ALL_ROUNDS = "All rounds"
_round_order = ["Qualification", "Team Final", "All-Around", "Apparatus Final"]
all_rounds = sorted(
    df["round"].dropna().unique().tolist(),
    key=lambda r: (_round_order.index(r) if r in _round_order else len(_round_order), r),
)
with st.container(border=True, key="ov_heatmap_help"):
    col_judges, col_help = st.columns([3, 7], gap="large")
    with col_judges:
        # Round filter: one round shows each routine's deviation; "All rounds" averages them per cell
        sel_round = st.selectbox("Round", options=[ALL_ROUNDS] + all_rounds, key="heatmap_round", filter_mode=None)
        # Judge filter: one checkbox per judge, all ticked by default
        st.markdown("Show judges")
        sel_judges = [
            name for name in all_judge_names
            if st.checkbox(name, value=True, key=f"heatmap_judge_{name}")
        ]
    with col_help:
        st.markdown(
            "**How to read this chart**\n\n"
            "Each cell shows how far a judge's score was from the final E score "
            "(the average of the middle four scores) for that gymnast. "
            + ("Cells show the mean across all rounds.\n\n" if sel_round == ALL_ROUNDS
               else "Cells show the selected round.\n\n")
            +
            f"- {_swatch('#92c5de')}**Light blue**: scored slightly below the panel (a little strict)\n"
            f"- {_swatch('#2166ac')}**Dark blue**: scored well below the panel (notably strict)\n"
            f"- {_swatch('#f4a582')}**Light red**: scored slightly above the panel (a little generous)\n"
            f"- {_swatch('#b2182b')}**Dark red**: scored well above the panel (notably generous)\n\n"
            "**What to look for**\n\n"
            "- A consistent, well-calibrated judge shows mostly light colors across all gymnasts.\n"
            "- Columns that are uniformly dark, or that flip sharply between colors, are worth reviewing.",
            unsafe_allow_html=True,
        )

pivot = heatmap_pivot(df if sel_round == ALL_ROUNDS else df[df["round"] == sel_round], sel_judges)

if not sel_judges:
    st.info("Tick at least one judge to show the heatmap.")
elif not pivot.empty:
    fig = fig_heatmap(pivot)
    tab_chart, tab_table = st.tabs(["Chart", "Data Table"])
    with tab_chart:
        st.plotly_chart(fig, use_container_width=True)
    with tab_table:
        pivot_display = pivot.round(3).rename_axis(index="Gymnast", columns="Judge")
        st.dataframe(pivot_display, use_container_width=True)
        st.download_button("⬇️ Download CSV", pivot_display.to_csv(), "heatmap.csv", "text/csv")

st.divider()

# ---------------------------------------------------------------------------
# Flagged scores table
# ---------------------------------------------------------------------------
st.subheader("Flagged Scores")

flagged_display = overview_flagged_table(df)

tab_flagged, tab_flagged_dl = st.tabs(["Table", "Download"])
with tab_flagged:
    st.dataframe(flagged_display, use_container_width=True)
with tab_flagged_dl:
    st.download_button("⬇️ Download flagged CSV", flagged_display.to_csv(index=False), "flagged_scores.csv", "text/csv")
