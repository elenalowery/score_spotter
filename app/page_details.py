"""Dashboard 3: Details."""
import streamlit as st
import pandas as pd

from app.shared import cached_scores_df, show_deviation_limits, sidebar_filters
from app.figures import (
    fig_counting_scores, fig_deviation_order, fig_judge_vs_control, fig_score_distribution,
    judge_flagged_table,
)
from core.metrics import judge_stats
from db.database import get_session

# Same page layout as the Overview page: content 28px from the sidebar and from the right edge,
# so the judge selector lines up with the Apparatus selector there. The top padding keeps the
# selector's label clear of Streamlit's 60px header bar.
st.markdown(
    """
<style>
.block-container { max-width:none; padding-left:28px; padding-right:28px; padding-top:3.75rem; }
[data-testid="stHeader"] { background:var(--chalk); }
.st-key-jd_filter { background:#fff; }
.st-key-jd_metrics [data-testid="stMetricValue"] { font-size:1.6rem; }
.st-key-jd_metrics [data-testid="stMetric"] { min-height:7.5rem; background:#fff; }
</style>
""",
    unsafe_allow_html=True,
)

df_full = cached_scores_df()
if df_full.empty or df_full["deviation"].isna().all():
    st.title("👤 Details")
    st.info("No analyzed data yet. Go to **Manage competition data** to import data and run the analysis.")
    st.stop()

df = sidebar_filters(df_full)

# Judge selector: labeled "<Event> - <Judge>", e.g. "Floor - A. Sokolov"
judge_options = df[["judge_id", "judge_name", "apparatus"]].drop_duplicates(subset=["judge_id"])
judge_options = judge_options.sort_values(["apparatus", "judge_name"])
judge_labels = {
    row.judge_id: f"{row.apparatus} - {row.judge_name}" for row in judge_options.itertuples()
}

# ---------------------------------------------------------------------------
# Header: title on the left, judge selector in the top right corner (same layout as the
# Apparatus selector on the Overview page). The columns stack on narrow screens.
# ---------------------------------------------------------------------------
c_title, c_filter = st.columns([3, 1], vertical_alignment="bottom")
c_title.title("👤 Details")
with c_filter.container(border=True, key="jd_filter"):
    judge_id = st.selectbox(
        "Select Judge",
        judge_options["judge_id"].tolist(),
        format_func=judge_labels.get,
        filter_mode=None,  # select from the list only; typing is disabled
    )

show_deviation_limits()

jdf = df[df["judge_id"] == judge_id].copy()
if jdf.empty:
    st.warning("No data for selected judge with current filters.")
    st.stop()

judge_name = jdf["judge_name"].iloc[0]
judge_country = jdf["judge_country"].iloc[0]

st.subheader(f"{judge_name} ({judge_country})")

# ---------------------------------------------------------------------------
# Key statistics
# ---------------------------------------------------------------------------
db = get_session()
try:
    stats = judge_stats(judge_id, db)
finally:
    db.close()

if stats:
    # Same compact white cards as the metrics on the Overview page
    with st.container(key="jd_metrics"):
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Scores", stats.get("n_scores", "—"), border=True)
        mean_dev = stats.get("mean_signed_dev")
        c2.metric("Mean Deviation", f"{mean_dev:+.3f}" if mean_dev is not None else "—",
                  help="Positive = generous, Negative = harsh", border=True)
        pct_red = stats.get("pct_red")
        c3.metric("🔴 Red Rate", f"{pct_red*100:.1f}%" if pct_red is not None else "—", border=True)
        std = stats.get("std_dev")
        c4.metric(
            "Consistency (σ)", f"{std:.3f}" if std is not None else "—",
            help="How steady the judge is from one score to the next. Lower = more consistent. "
                 "Example: a judge who is always about 0.2 above the final score is very consistent "
                 "(low number), even though generous. A judge who is 0.5 above on one gymnast and "
                 "0.5 below on the next is inconsistent (high number).",
            border=True,
        )

st.divider()

# ---------------------------------------------------------------------------
# Counting scores (left, 30% of the width) and deviation in running order (right, 70%), side by side.
# Both charts get the same height so that they line up. When there is no counting-score
# data, the deviation chart uses the full width.
# ---------------------------------------------------------------------------
CHART_HEIGHT = 340
fig_rank = fig_counting_scores(jdf)
fig_dev = fig_deviation_order(jdf, st.session_state["deviation_limits"])
# Half-width charts: little blank space above the plot, legend above the plot instead of beside it
fig_dev.update_layout(
    height=CHART_HEIGHT, margin=dict(t=30, b=10),
    legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1),
)

if fig_rank is not None:
    fig_rank.update_layout(height=CHART_HEIGHT, margin=dict(t=30, b=10))
    # Narrow column: put "(dropped)" on a second line so the labels stay horizontal and fit
    categories = [trace.x[0] for trace in fig_rank.data]
    fig_rank.update_xaxes(
        tickmode="array", tickvals=categories, ticktext=[c.replace(" (", "<br>(") for c in categories], tickangle=0,
    )
    col_rank, col_dev = st.columns([3, 7])
    with col_rank:
        st.subheader("Counting scores")
        st.plotly_chart(fig_rank, use_container_width=True)
else:
    col_dev = st.container()

with col_dev:
    st.subheader("Deviation in Running Order")
    st.plotly_chart(fig_dev, use_container_width=True)

# ---------------------------------------------------------------------------
# 2. Judge vs control scatter
# ---------------------------------------------------------------------------
fig_ctrl = fig_judge_vs_control(jdf)  # None when E-control is off
if fig_ctrl is not None:
    st.subheader("Judge Score vs E-control")
    st.plotly_chart(fig_ctrl, use_container_width=True)

# ---------------------------------------------------------------------------
# 3. Flagged scores table
# ---------------------------------------------------------------------------
st.subheader("Flagged Scores")

display = judge_flagged_table(jdf)
if display.empty:
    st.success("No red flags for this judge with current filters.")
else:
    st.dataframe(display, use_container_width=True)
    st.download_button("⬇️ Download CSV", display.to_csv(index=False), f"{judge_name}_flags.csv", "text/csv")

st.divider()

# ---------------------------------------------------------------------------
# Distribution of this judge's scores over the score ranges that have their own allowed deviation
# ---------------------------------------------------------------------------
st.subheader("Scores per Score Range")
st.plotly_chart(fig_score_distribution(jdf), use_container_width=True)
