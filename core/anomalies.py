"""Anomaly detection for judge scores.

Methods implemented:
1. Robust z-score based on judge's personal baseline within a competition.
2. Rank-pattern anomaly: judge is on opposite extreme from their habit.
3. Control-score anomaly: deviation from control is unusual for this judge.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from config import (
    DEFAULT_ANOMALY_REVIEW_Z,
    DEFAULT_ANOMALY_STRONG_Z,
    DEFAULT_MIN_SCORES_FOR_ANOMALY,
)
from db.models import ScoreMetric, Score, Performance

_MAD_SCALE = 1.4826  # converts MAD to consistent sigma estimate


def robust_z(values: np.ndarray, value: float) -> Optional[float]:
    """Compute robust z-score for a single value given a reference distribution."""
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    if mad == 0:
        return None
    return abs(value - median) / (_MAD_SCALE * mad)


def _anomaly_flag(z: Optional[float], review_z: float, strong_z: float) -> Optional[str]:
    if z is None:
        return None
    if z >= strong_z:
        return "strong"
    if z >= review_z:
        return "review"
    return None


def compute_anomalies(
    db: Session,
    competition_id: Optional[str] = None,
    min_scores: int = DEFAULT_MIN_SCORES_FOR_ANOMALY,
    review_z: float = DEFAULT_ANOMALY_REVIEW_Z,
    strong_z: float = DEFAULT_ANOMALY_STRONG_Z,
) -> None:
    """Compute anomaly_z and anomaly_flag for all ScoreMetric rows."""
    from core.metrics import load_scores_df

    df = load_scores_df(db, competition_id=competition_id)
    if df.empty:
        return

    # Group by judge + competition to build baselines
    for (jid, comp), grp in df.groupby(["judge_id", "competition_id"]):
        devs = grp["deviation"].dropna().values
        if len(devs) < min_scores:
            # Mark all as insufficient data
            score_ids = _get_score_ids(db, grp)
            for sid in score_ids:
                m = db.query(ScoreMetric).filter_by(score_id=sid).first()
                if m:
                    m.anomaly_z = None
                    m.anomaly_flag = "insufficient_data"
            continue

        # Method 1: robust z-score per score
        for _, row in grp.iterrows():
            if pd.isna(row["deviation"]):
                continue
            # Exclude the score itself from its own baseline
            others = np.array([d for d in devs if d != row["deviation"]])
            if len(others) < min_scores - 1:
                continue
            z = robust_z(others, row["deviation"])
            flag = _anomaly_flag(z, review_z, strong_z)

            # Method 2: rank-pattern check
            rank_flag = _rank_pattern_flag(grp, row)

            # Method 3: control deviation
            ctrl_flag = _ctrl_anomaly_flag(grp, row, review_z, strong_z)

            # Combine: use the most severe flag
            combined = _combine_flags(flag, rank_flag, ctrl_flag)

            # Update db row
            sid = _score_id_for_row(db, row)
            if sid:
                m = db.query(ScoreMetric).filter_by(score_id=sid).first()
                if m:
                    m.anomaly_z = float(z) if z is not None else None
                    m.anomaly_flag = combined

    db.commit()


def _rank_pattern_flag(grp: pd.DataFrame, row) -> Optional[str]:
    """Flag if judge is on opposite extreme from their habit."""
    ranks = grp["panel_rank"].dropna().values
    if len(ranks) < 5:
        return None
    n_panel = int(grp["panel_rank"].max()) if grp["panel_rank"].notna().any() else 6
    n_highest = (ranks == 1).sum()
    n_lowest = (ranks == n_panel).sum()
    total = len(ranks)
    habit_high = n_highest / total > 0.4
    habit_low = n_lowest / total > 0.4
    current_rank = row.get("panel_rank")
    if current_rank is None or pd.isna(current_rank):
        return None
    if habit_high and current_rank == n_panel:
        return "review"
    if habit_low and current_rank == 1:
        return "review"
    return None


def _ctrl_anomaly_flag(
    grp: pd.DataFrame, row, review_z: float, strong_z: float
) -> Optional[str]:
    """Flag if deviation from control is unusual for this judge."""
    ctrl_devs = grp["ctrl_deviation"].dropna().values
    if len(ctrl_devs) < 5 or pd.isna(row.get("ctrl_deviation")):
        return None
    z = robust_z(ctrl_devs, row["ctrl_deviation"])
    return _anomaly_flag(z, review_z, strong_z)


def _combine_flags(*flags) -> Optional[str]:
    priority = {"strong": 2, "review": 1, "insufficient_data": -1}
    best = None
    best_score = -999
    for f in flags:
        if f and priority.get(f, 0) > best_score:
            best = f
            best_score = priority[f]
    return best


def _score_id_for_row(db: Session, row) -> Optional[int]:
    score = (
        db.query(Score)
        .filter_by(performance_id=row["performance_id"], judge_id=row["judge_id"])
        .filter(Score.score_role == "E")
        .first()
    )
    return score.id if score else None


def _get_score_ids(db: Session, grp: pd.DataFrame) -> list[int]:
    ids = []
    for _, row in grp.iterrows():
        sid = _score_id_for_row(db, row)
        if sid:
            ids.append(sid)
    return ids


def build_control_chart_data(df: pd.DataFrame, judge_id: str, k: float = 3.0) -> dict:
    """Build control chart series for a judge (deviation in running order)."""
    jdf = df[df["judge_id"] == judge_id].copy()
    jdf = jdf.sort_values("competition_date")
    devs = jdf["deviation"].dropna().values
    if len(devs) < 2:
        return {}
    median = np.median(devs)
    mad = np.median(np.abs(devs - median))
    sigma = _MAD_SCALE * mad
    ucl = median + k * sigma
    lcl = median - k * sigma

    # Run detection: 7 consecutive points on one side
    runs = _detect_runs(devs, median)

    return {
        "x": list(range(len(devs))),
        "deviation": devs.tolist(),
        "center": float(median),
        "ucl": float(ucl),
        "lcl": float(lcl),
        "sigma": float(sigma),
        "beyond_limits": [int(d > ucl or d < lcl) for d in devs],
        "runs": runs,
        "labels": jdf.loc[jdf["deviation"].notna(), "gymnast_name"].tolist(),
    }


def _detect_runs(devs: np.ndarray, center: float, run_length: int = 7) -> list[int]:
    """Return list of 1/0 flags: 1 if this point is part of a run of ≥ run_length on one side."""
    flags = [0] * len(devs)
    signs = [1 if d >= center else -1 for d in devs]
    i = 0
    while i < len(signs):
        j = i
        while j < len(signs) and signs[j] == signs[i]:
            j += 1
        length = j - i
        if length >= run_length:
            for k in range(i, j):
                flags[k] = 1
        i = j
    return flags
