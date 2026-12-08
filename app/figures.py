"""Charts and tables shared by the dashboard pages and the PDF reports.

Each function builds one element (a Plotly figure or a table) from the scores DataFrame, so the
pages and the reports always show the same thing.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from app.shared import FLAG_COLORS, friendly, number_rows
from config import DEVIATION_BANDS
from core.anomalies import build_control_chart_data
from core.metrics import allowed_deviation, band_key
from core.scoring import dropped_per_side


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

def overview_kpis(df: pd.DataFrame) -> list[tuple[str, str]]:
    """Headline numbers for a set of scores (label, value)."""
    n_scores = len(df)
    n_red = int((df["flag_level"] == "red").sum())
    n_anomaly = int(df["anomaly_flag"].isin(["review", "strong"]).sum())
    pct_ctrl = df["control_score"].notna().mean() if n_scores else 0
    return [
        ("Performances", str(df["performance_id"].nunique())),
        ("Scores", str(n_scores)),
        ("Red", f"{n_red} ({n_red / n_scores * 100:.1f}%)" if n_scores else "—"),
        ("Anomalies", str(n_anomaly)),
        ("E-control Coverage", "Off" if not pct_ctrl else f"{pct_ctrl * 100:.0f}%"),
    ]


_FLAG_NAMES = {"green": "Green", "red": "Red"}


def _rename_flag_traces(fig: go.Figure) -> None:
    """Show capitalised flag names in legends; the internal flag values are lower case."""
    fig.for_each_trace(lambda t: t.update(name=_FLAG_NAMES.get(t.name, t.name)))


def fig_score_distribution(df: pd.DataFrame) -> go.Figure:
    """Number of scores in each score range that has its own allowed deviation."""
    keys = df["final_e"].map(band_key)
    counts = [int((keys == key).sum()) for key, _, _, _ in DEVIATION_BANDS]
    fig = go.Figure(go.Bar(
        x=[label for _, label, _, _ in DEVIATION_BANDS],
        y=counts,
        text=counts,
        textposition="outside",
        marker_color="#3b82d4",
        hovertemplate="Score range %{x}<br>Scores: %{y}<extra></extra>",
    ))
    fig.update_layout(
        height=300,
        xaxis_title="Score range (final E score)",
        yaxis_title="Number of scores",
        yaxis=dict(range=[0, max(counts + [1]) * 1.15]),
        margin=dict(t=20),
    )
    return fig


def fig_flag_counts(df: pd.DataFrame) -> Optional[go.Figure]:
    flag_counts = df.groupby(["judge_name", "flag_level"]).size().reset_index(name="count")
    if flag_counts.empty:
        return None
    fig = px.bar(
        flag_counts,
        x="judge_name",
        y="count",
        color="flag_level",
        color_discrete_map=FLAG_COLORS,
        category_orders={"flag_level": ["green", "red"]},
        labels={"count": "Scores", "judge_name": "Judge", "flag_level": "Flag"},
        barmode="stack",
    )
    fig.update_layout(legend_title="Flag Level", height=350)
    _rename_flag_traces(fig)
    return fig


def heatmap_pivot(df: pd.DataFrame, judges: Optional[list] = None) -> pd.DataFrame:
    """Gymnast (rows) by judge (columns) table of mean deviation."""
    pivot = df.pivot_table(index="gymnast_name", columns="judge_name", values="deviation", aggfunc="mean")
    if not pivot.empty and judges is not None:
        cols = [c for c in pivot.columns if c in judges]
        if cols:
            pivot = pivot[cols]
    return pivot


def fig_heatmap(pivot: pd.DataFrame) -> go.Figure:
    cell_text = pivot.map(lambda v: f"{v:+.2f}" if pd.notna(v) else "—").values.tolist()
    max_abs = max(abs(pivot.values[pd.notna(pivot.values)]).max(), 0.1) if pivot.notna().any().any() else 0.5
    fig = go.Figure(go.Heatmap(
        z=pivot.values.tolist(),
        x=pivot.columns.tolist(),
        y=pivot.index.tolist(),
        text=cell_text,
        texttemplate="%{text}",
        colorscale="RdBu_r",
        zmid=0,
        zmin=-max_abs,
        zmax=max_abs,
        colorbar=dict(title="Deviation"),
        hoverongaps=False,
        hovertemplate="Gymnast: %{y}<br>Judge: %{x}<br>Deviation: %{z:.3f}<extra></extra>",
    ))
    fig.update_layout(
        height=max(300, 35 * len(pivot.index) + 100),
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis_title="Judge",
        yaxis_title="Gymnast",
    )
    return fig


def overview_flagged_table(df: pd.DataFrame) -> pd.DataFrame:
    flagged = df[df["flag_level"] == "red"].copy()
    flagged["flag_icon"] = flagged["deviation"].apply(
        lambda dev: "🟢⬆️" if dev > 0 else ("🔴⬇️" if dev < 0 else "—")
    )
    display_cols = [
        "flag_icon", "judge_name", "gymnast_name", "apparatus",
        "round", "e_score", "final_e", "deviation", "anomaly_flag",
    ]
    available = [c for c in display_cols if c in flagged.columns]
    return number_rows(friendly(flagged[available].sort_values("deviation", key=abs, ascending=False)))


# ---------------------------------------------------------------------------
# Details (one judge)
# ---------------------------------------------------------------------------

def judge_assessment(stats: dict) -> tuple[str, str]:
    """Traffic-light assessment for a judge: (level, markdown text); level is error, warning or success."""
    pct_red = stats.get("pct_red", 0) or 0
    if pct_red > 0.10:
        return "error", "**Assessment: Concern** — Red rate exceeds 10%"
    return "success", "**Assessment: Consistent** — Within normal parameters"


def fig_counting_scores(jdf: pd.DataFrame) -> Optional[go.Figure]:
    """Counted vs dropped scores. A score shared with another judge counts: only a score that is
    alone at the top or the bottom of the panel is shown as dropped."""
    if "panel_rank" not in jdf.columns or not jdf["panel_rank"].notna().any():
        return None
    jdf = jdf[jdf["panel_rank"].notna()]
    ties = jdf["panel_tie"].fillna(1).astype(int) if "panel_tie" in jdf.columns else pd.Series(1, index=jdf.index)
    # Ranks are shared on a tie (9.5, 9.5, 9.4 -> 1, 1, 3), so the rank of the lowest group plus its size is the panel size
    n_panel = int((jdf["panel_rank"].astype(int) + ties - 1).max())

    def rank_category(r, tie):
        if tie > 1:
            return "Counted"
        if r == 1:
            return "Highest (dropped)"
        if r == n_panel:
            return "Lowest (dropped)"
        if dropped_per_side(n_panel) == 2 and r in (2, n_panel - 1):
            return "2nd (dropped zone)" if r == 2 else f"{n_panel-1}th (dropped zone)"
        return "Counted"

    cats = pd.Series(
        [rank_category(r, t) for r, t in zip(jdf["panel_rank"].astype(int), ties)], index=jdf.index,
    )
    rank_counts = cats.value_counts().reset_index()
    rank_counts.columns = ["Category", "Count"]
    fig = px.bar(rank_counts, x="Category", y="Count", color="Category",
                 labels={"Count": "Occurrences"},
                 color_discrete_sequence=px.colors.qualitative.Set2)
    fig.update_layout(showlegend=False, height=300)
    return fig


def fig_deviation_order(jdf: pd.DataFrame, limits: dict[str, float]) -> go.Figure:
    jdf_sorted = jdf.sort_values("competition_date").reset_index(drop=True)
    jdf_sorted["order"] = range(len(jdf_sorted))

    fig = go.Figure()
    # Allowed deviation: it depends on the range of the final score, so it is drawn as a step line
    allowed = jdf_sorted["final_e"].map(lambda s: allowed_deviation(s, limits))
    for sign, name in ((1, "Allowed deviation"), (-1, None)):
        fig.add_trace(go.Scatter(
            x=jdf_sorted["order"], y=sign * allowed, mode="lines", line_shape="hv",
            line=dict(color="#4caf50", dash="dash", width=1.5),
            name="Allowed deviation", showlegend=name is not None, hoverinfo="skip",
        ))

    # Rolling median
    if len(jdf_sorted) >= 3:
        roll = jdf_sorted["deviation"].rolling(window=5, min_periods=1, center=True).median()
        fig.add_trace(go.Scatter(
            x=jdf_sorted["order"], y=roll,
            mode="lines", name="Rolling median",
            line=dict(color="black", dash="dot", width=2),
        ))

    colors = jdf_sorted["flag_level"].map(FLAG_COLORS)
    fig.add_trace(go.Scatter(
        x=jdf_sorted["order"],
        y=jdf_sorted["deviation"],
        mode="markers+lines",
        marker=dict(color=colors, size=9),
        line=dict(color="#aaa", width=1),
        name="Deviation",
        hovertemplate="Order: %{x}<br>Deviation: %{y:.3f}<br>%{customdata}",
        customdata=jdf_sorted["gymnast_name"] + " – " + jdf_sorted["apparatus"],
    ))
    fig.add_hline(y=0, line_dash="dash", line_color="black", opacity=0.4)
    fig.update_layout(height=350, yaxis_title="Deviation", xaxis_title="Running Order")
    return fig


def fig_judge_vs_control(jdf: pd.DataFrame) -> Optional[go.Figure]:
    if not jdf["control_score"].notna().any():
        return None
    jdf_ctrl = jdf[jdf["control_score"].notna()]
    fig = px.scatter(
        jdf_ctrl, x="control_score", y="e_score",
        color="flag_level", color_discrete_map=FLAG_COLORS,
        hover_data=["gymnast_name", "apparatus", "ctrl_deviation"],
        labels={"e_score": "Judge Score", "control_score": "E-control"},
    )
    min_c = min(jdf_ctrl["control_score"].min(), jdf_ctrl["e_score"].min()) - 0.1
    max_c = max(jdf_ctrl["control_score"].max(), jdf_ctrl["e_score"].max()) + 0.1
    _rename_flag_traces(fig)
    fig.update_layout(legend_title="Flag")
    fig.add_trace(go.Scatter(
        x=[min_c, max_c], y=[min_c, max_c],
        mode="lines", line=dict(dash="dash", color="black"), name="Ideal",
    ))
    fig.update_layout(height=400)
    return fig


def judge_flagged_table(jdf: pd.DataFrame) -> pd.DataFrame:
    """Red scores of one judge; empty DataFrame when there are none."""
    flagged = jdf[jdf["flag_level"] == "red"].copy()
    if flagged.empty:
        return pd.DataFrame()
    flagged["flag_icon"] = flagged["deviation"].apply(
        lambda dev: "🟢⬆️" if dev > 0 else ("🔴⬇️" if dev < 0 else "—")
    )
    display = flagged[[
        "flag_icon", "gymnast_name", "apparatus", "round",
        "e_score", "final_e", "deviation",
        "ctrl_deviation", "anomaly_flag",
    ]].sort_values("deviation", key=abs, ascending=False).reset_index(drop=True)
    return number_rows(friendly(display))


# ---------------------------------------------------------------------------
# Anomalies (one judge)
# ---------------------------------------------------------------------------

def fig_anomaly_control_chart(df: pd.DataFrame, judge_id: str, judge_name: str) -> Optional[go.Figure]:
    chart_data = build_control_chart_data(df, judge_id)
    if not chart_data:
        return None
    devs = chart_data["deviation"]
    x = chart_data["x"]
    ucl = chart_data["ucl"]
    lcl = chart_data["lcl"]
    center = chart_data["center"]
    beyond = chart_data["beyond_limits"]
    runs = chart_data["runs"]
    labels = chart_data.get("labels", x)

    marker_colors = []
    for i in range(len(devs)):
        if beyond[i]:
            marker_colors.append("#e53935")
        elif runs[i]:
            marker_colors.append("#ff9800")
        else:
            marker_colors.append("#1976d2")

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=[ucl] * len(x), mode="lines",
        line=dict(color="red", dash="dash"), name="Upper limit",
    ))
    fig.add_trace(go.Scatter(
        x=x, y=[lcl] * len(x), mode="lines",
        line=dict(color="red", dash="dash"), name="Lower limit",
    ))
    fig.add_trace(go.Scatter(
        x=x, y=[center] * len(x), mode="lines",
        line=dict(color="black", dash="dot"), name="Typical (median)",
    ))
    fig.add_trace(go.Scatter(
        x=x, y=devs,
        mode="markers+lines",
        marker=dict(color=marker_colors, size=10),
        line=dict(color="#aaa", width=1),
        name="Deviation",
        hovertext=labels,
        hovertemplate="Gymnast: %{hovertext}<br>Deviation: %{y:.3f}<extra></extra>",
    ))
    fig.update_layout(
        title=f"Control Chart: {judge_name}",
        height=400,
        yaxis_title="Deviation from Final Score",
        xaxis_title="Running Order",
    )
    return fig


def anomaly_records(df: pd.DataFrame, judge_id: str) -> pd.DataFrame:
    """Anomalies of one judge (system-flagged, plus any a reviewer changed), with a plain-language reason.

    Adds the columns reason, status_now, decision and note.
    """
    from core.overrides import STATUS_LABELS, DEFAULT_LABEL

    judge_medians = df.groupby("judge_id")["deviation"].median().reset_index()
    judge_medians.columns = ["judge_id", "judge_median_dev"]
    anomaly_df = df[
        (df["judge_id"] == judge_id)
        & (df["anomaly_flag_default"].isin(["review", "strong"]) | df["override_status"].notna())
    ].copy()
    if anomaly_df.empty:
        return anomaly_df

    anomaly_df = anomaly_df.merge(judge_medians, on="judge_id", how="left")

    def build_reason(row):
        med = row.get("judge_median_dev")
        z = row.get("anomaly_z")
        dev = row.get("deviation")
        parts = []
        if pd.notna(med) and pd.notna(dev):
            parts.append(f"Usually {med:+.2f}, this score {dev:+.2f}")
        if z is not None and not pd.isna(z):
            parts.append(f"z = {z:.1f}")
        if row.get("anomaly_flag_default") == "strong":
            parts.append("⚡ Strong anomaly")
        return "; ".join(parts) if parts else "Flagged"

    anomaly_df["reason"] = anomaly_df.apply(build_reason, axis=1)
    anomaly_df = anomaly_df.sort_values("anomaly_z", ascending=False, na_position="last").reset_index(drop=True)

    def _status_label(v):
        return STATUS_LABELS.get(v, "—") if pd.notna(v) else "—"

    anomaly_df["status_now"] = [
        STATUS_LABELS["none"] if pd.notna(o) and o == "none" else _status_label(f)
        for o, f in zip(anomaly_df["override_status"], anomaly_df["anomaly_flag"])
    ]
    anomaly_df["system_status"] = anomaly_df["anomaly_flag_default"].map(_status_label)
    anomaly_df["decision"] = anomaly_df["override_status"].map(STATUS_LABELS).fillna(DEFAULT_LABEL)
    anomaly_df["note"] = anomaly_df["override_note"].fillna("")
    return anomaly_df


# ---------------------------------------------------------------------------
# Bias (one judge)
# ---------------------------------------------------------------------------

def bias_assessment(bias: dict) -> tuple[str, str]:
    """Plain-language assessment of home bias: (level, markdown text); level is warning, error, info or success."""
    n_own = bias["n_own"]
    if bias["caution"]:
        return "warning", f"Only {n_own} own-country scores. With so few, treat the results as a hint, not proof."
    if bias["ci_lo"] is not None and bias["ci_lo"] > 0:
        return "error", "**Assessment: Review** — This judge scores their own gymnasts clearly higher than other gymnasts."
    if bias["ci_hi"] is not None and bias["ci_hi"] < 0:
        return "info", "**Assessment: Note** — This judge scores their own gymnasts lower than other gymnasts."
    return "success", "**Assessment: No clear home bias** — Own-gymnast scores are in line with the judge's usual pattern."


def own_gymnasts_frame(jdf: pd.DataFrame) -> pd.DataFrame:
    """The judge's scores for gymnasts from their own country, sorted, with a unique label per row."""
    own_df = jdf[jdf["is_own_country"] == True].copy()  # noqa: E712
    if own_df.empty:
        return own_df
    own_df = own_df.sort_values("deviation", ascending=True).reset_index(drop=True)
    own_df["label"] = own_df["gymnast_name"] + " (" + own_df["round"].astype(str) + ")"
    # Make labels unique if the same gymnast/round repeats
    own_df["label"] = own_df["label"] + own_df.groupby("label").cumcount().map(lambda n: "" if n == 0 else f" #{n + 1}")
    return own_df


def fig_own_scores(df: pd.DataFrame, own_df: pd.DataFrame, judge_id: str, judge_name: str) -> go.Figure:
    others = df[df["performance_id"].isin(own_df["performance_id"]) & (df["judge_id"] != judge_id)]
    others = others.merge(own_df[["performance_id", "label"]], on="performance_id")

    fig = go.Figure()
    # Connector between final score and judge's score
    for r in own_df.itertuples():
        fig.add_trace(go.Scatter(
            x=[r.final_e, r.e_score], y=[r.label, r.label], mode="lines",
            line=dict(color="#bbbbbb", width=2), showlegend=False, hoverinfo="skip",
        ))
    fig.add_trace(go.Scatter(
        x=others["e_score"], y=others["label"], mode="markers", name="Other judges",
        marker=dict(color="#b0b0b0", size=8),
        customdata=others["judge_name"],
        hovertemplate="%{customdata}: %{x:.3f}<extra>Other judge</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=own_df["final_e"], y=own_df["label"], mode="markers", name="Final score",
        marker=dict(color="black", size=12, symbol="diamond"),
        hovertemplate="Final score: %{x:.3f}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=own_df["e_score"], y=own_df["label"], mode="markers", name=f"{judge_name}",
        marker=dict(color="#1565c0", size=14),
        customdata=own_df["deviation"],
        hovertemplate="Judge's score: %{x:.3f}<br>Deviation: %{customdata:+.3f}<extra></extra>",
    ))
    fig.update_layout(
        height=max(300, 45 * len(own_df) + 120),
        xaxis_title="E Score",
        yaxis=dict(title="", categoryorder="array", categoryarray=own_df["label"].tolist()),
        margin=dict(l=10, r=10, t=30, b=10),
        legend=dict(orientation="h", y=1.08),
    )
    return fig


def fig_own_rank(df: pd.DataFrame, own_df: pd.DataFrame) -> Optional[tuple[go.Figure, int, int]]:
    """Bar chart of the judge's panel rank for own gymnasts; returns (figure, n_highest, n_scores)."""
    ranks = own_df["panel_rank"].dropna().astype(int)
    if ranks.empty:
        return None
    n_panel = int(df["panel_rank"].dropna().max())
    rank_counts = ranks.value_counts().reindex(range(1, n_panel + 1), fill_value=0)

    def _rank_label(r: int) -> str:
        if r == 1:
            return "Highest"
        if r == n_panel:
            return "Lowest"
        return {2: "2nd", 3: "3rd"}.get(r, f"{r}th")

    fig = go.Figure(go.Bar(
        x=[_rank_label(r) for r in rank_counts.index],
        y=rank_counts.values,
        marker_color=["#e53935" if r == 1 else "#90a4ae" for r in rank_counts.index],
        text=rank_counts.values,
        textposition="outside",
        hovertemplate="%{x}: %{y} scores<extra></extra>",
    ))
    fig.update_layout(
        height=320,
        xaxis_title="Judge's rank on the panel (for own gymnasts)",
        yaxis_title="Number of scores",
        yaxis=dict(dtick=1, range=[0, max(rank_counts.max() + 1, 2)]),
        margin=dict(l=10, r=10, t=30, b=10),
    )
    return fig, int(rank_counts.get(1, 0)), len(ranks)


def own_country_table(own_df: pd.DataFrame) -> pd.DataFrame:
    own_table = own_df.copy()
    own_table["flag_icon"] = own_table["deviation"].apply(
        lambda dev: "🟢⬆️" if dev > 0 else ("🔴⬇️" if dev < 0 else "—")
    )
    return friendly(
        own_table[[
            "flag_icon", "gymnast_name", "apparatus", "round",
            "e_score", "final_e", "deviation", "ctrl_deviation",
        ]].sort_values("deviation", ascending=False).reset_index(drop=True)
    )
