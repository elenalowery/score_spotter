"""Dashboard 5: Bias (home-country analysis, one judge at a time, own-country gymnasts only)."""
import streamlit as st
import pandas as pd

from app.shared import cached_scores_df, sidebar_filters, friendly
from app.figures import (
    own_gymnasts_frame, bias_assessment, fig_own_scores, fig_own_rank, own_country_table,
)
from core.bias import home_bias_all_judges, home_bias_for_judge

# Same page layout as the Details page: content 28px from the sidebar and from the right edge,
# judge selector in the top right corner, compact white metric cards.
st.markdown(
    """
<style>
.block-container { max-width:none; padding-left:28px; padding-right:28px; padding-top:3.75rem; }
[data-testid="stHeader"] { background:var(--chalk); }
.st-key-bias_filter { background:#fff; }
.st-key-bias_metrics [data-testid="stMetricValue"] { font-size:1.6rem; }
.st-key-bias_metrics [data-testid="stMetric"] { min-height:7.5rem; background:#fff; }
</style>
""",
    unsafe_allow_html=True,
)

df_full = cached_scores_df()
if df_full.empty or df_full["deviation"].isna().all():
    st.title("🏳️ Bias")
    st.info("No analyzed data yet. Go to **Manage competition data** to import data and run the analysis.")
    st.stop()

df = sidebar_filters(df_full)


@st.cache_data(ttl=60, scope="session")
def _all_judges_bias(competition_id: str) -> pd.DataFrame:
    return home_bias_all_judges(cached_scores_df(competition_id))


# ---------------------------------------------------------------------------
# Header: title on the left, judge selector in the top right corner.
# Selector labeled "<Event> - <Judge>", e.g. "Floor - A. Sokolov". The columns stack on narrow screens.
# ---------------------------------------------------------------------------
judge_options = (
    df[["judge_id", "judge_name", "apparatus"]]
    .drop_duplicates(subset=["judge_id"])
    .sort_values(["apparatus", "judge_name"])
)
judge_labels = {r.judge_id: f"{r.apparatus} - {r.judge_name}" for r in judge_options.itertuples()}
c_title, c_filter = st.columns([3, 1], vertical_alignment="bottom")
c_title.title("🏳️ Bias")
with c_filter.container(border=True, key="bias_filter"):
    judge_id = st.selectbox(
        "Select Judge",
        judge_options["judge_id"].tolist(),
        format_func=judge_labels.get,
        filter_mode=None,  # select from the list only; typing is disabled
    )

jdf = df[df["judge_id"] == judge_id]
judge_name = jdf["judge_name"].iloc[0]
judge_country = jdf["judge_country"].iloc[0]
st.subheader(f"{judge_name} ({judge_country})")

own_df = own_gymnasts_frame(jdf)
if own_df.empty:
    st.info(f"{judge_name} did not judge any gymnasts from {judge_country} in this competition.")
    st.stop()

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
bias = home_bias_for_judge(judge_id, df)
n_own = bias["n_own"]
mean_own = bias["mean_dev_own"]
mean_other = bias["mean_dev_other"]
gap = bias["home_bias_index"]

with st.container(key="bias_metrics"):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Own-country scores", n_own, border=True)
    c2.metric(
        "Avg deviation: own gymnasts", f"{mean_own:+.3f}" if mean_own is not None else "—",
        help="Average of (judge's score − final score) for gymnasts from the judge's own country. "
             "Positive = scored them higher than the final score.",
        border=True,
    )
    c3.metric(
        "Avg deviation: other gymnasts", f"{mean_other:+.3f}" if mean_other is not None else "—",
        help="The same average for gymnasts from other countries. This is the judge's normal habit, for comparison.",
        border=True,
    )
    c4.metric(
        "Home bias", f"{gap:+.3f}" if gap is not None else "—",
        help="Own-gymnast average minus other-gymnast average. "
             "Example: +0.20 means the judge scores their own gymnasts about 0.2 higher than they would "
             "be expected to, based on how they score everyone else.",
        border=True,
    )

level, text = bias_assessment(bias)
icon = {"warning": "⚠️", "error": "🔴", "info": "🔵", "success": "✅"}[level]
{"warning": st.warning, "error": st.error, "info": st.info, "success": st.success}[level](f"{icon} {text}")

st.divider()

# ---------------------------------------------------------------------------
# Chart 1: judge's score vs final score vs rest of panel, per own gymnast
# ---------------------------------------------------------------------------
st.subheader("Own Gymnasts: Judge's Score vs Final Score")
st.caption(
    "Each row is one performance by a gymnast from the judge's country. "
    "The big blue dot is this judge's score, the black diamond is the final score, "
    "and the small gray dots are the other judges' scores. "
    "A blue dot far to the right of the gray dots means this judge scored higher than the rest of the panel."
)

fig_scores = fig_own_scores(df, own_df, judge_id, judge_name)
st.plotly_chart(fig_scores, use_container_width=True)

# ---------------------------------------------------------------------------
# Chart 2: where did the judge rank among the panel for own gymnasts?
# ---------------------------------------------------------------------------
st.subheader("Own Gymnasts: Where the Judge's Score Ranked on the Panel")
st.caption("1st = this judge gave the highest score on the panel. Many 1st places for own gymnasts is worth a closer look.")

rank_result = fig_own_rank(df, own_df)
if rank_result is None:
    st.info("Panel ranking is not available for these scores.")
else:
    fig_rank, n_top, n_ranked = rank_result
    st.plotly_chart(fig_rank, use_container_width=True)
    st.markdown(f"**{judge_name} gave the highest score on the panel in {n_top} of {n_ranked} own-gymnast performances.**")

st.divider()

# ---------------------------------------------------------------------------
# Own-country scores table (this judge)
# ---------------------------------------------------------------------------
st.subheader("Own-Country Scores Detail")

display = own_country_table(own_df)
st.dataframe(display, use_container_width=True, hide_index=True)
st.download_button("⬇️ Download CSV", display.to_csv(index=False), f"{judge_name}_own_country_scores.csv", "text/csv")

# ---------------------------------------------------------------------------
# Optional: all-judges summary
# ---------------------------------------------------------------------------
if st.toggle("Compare all judges (bias summary table)", value=False):
    bias_df = _all_judges_bias(df["competition_id"].iloc[0])
    bias_df = bias_df.merge(
        df[["judge_id", "judge_name", "judge_country"]].drop_duplicates(), on="judge_id", how="left"
    ).dropna(subset=["home_bias_index"])

    summary_cols = [
        "judge_name", "judge_country", "n_own", "n_other",
        "mean_dev_own", "mean_dev_other", "home_bias_index",
        "ci_lo", "ci_hi", "p_value", "effect_size",
        "n_own_ctrl", "home_bias_index_ctrl", "ci_lo_ctrl", "ci_hi_ctrl", "p_value_ctrl",
    ]
    # Hide the E-control columns when E-control is off (the index is empty for every judge then)
    ctrl_off = bias_df["home_bias_index_ctrl"].isna().all()
    avail = [
        c for c in summary_cols
        if c in bias_df.columns and not (ctrl_off and c.endswith("_ctrl"))
    ]
    st.dataframe(
        friendly(bias_df[avail].map(lambda v: f"{v:+.3f}" if isinstance(v, float) else v)),
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "⬇️ Download bias summary CSV", friendly(bias_df[avail]).to_csv(index=False),
        "home_bias_summary.csv", "text/csv",
    )
