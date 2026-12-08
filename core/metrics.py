"""Per-score and per-judge metrics computation.

All metrics are derived from raw scores and stored in score_metrics.
This module can be called after an import or a settings change.
"""
from __future__ import annotations

import json
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from config import DEVIATION_BANDS
from db.control import control_active, control_scores_map
from db.models import ControlScore, Performance, Score, ScoreMetric, Settings


# ---------------------------------------------------------------------------
# Allowed deviation per score range
# ---------------------------------------------------------------------------

def limit_setting_key(band_key: str) -> str:
    """Name of the Settings row that stores the allowed deviation of one score range."""
    return f"dev_limit_{band_key}"


def get_deviation_limits(db: Session) -> dict[str, float]:
    """Allowed deviation per score range (band key -> points); defaults where nothing is saved."""
    saved = {s.key: s.value for s in db.query(Settings).filter(Settings.key.like("dev_limit_%")).all()}
    return {key: float(saved.get(limit_setting_key(key), default)) for key, _, _, default in DEVIATION_BANDS}


def band_key(final_e: float) -> str:
    """Key of the score range that the final E score of a performance falls in."""
    for key, _, lower, _ in DEVIATION_BANDS:
        if lower is None or final_e >= lower:
            return key
    return DEVIATION_BANDS[-1][0]  # unreachable: the last range has no lower bound


def allowed_deviation(final_e: float, limits: dict[str, float]) -> float:
    """Allowed deviation of a judge's E-score from the final E score; set by the range of the final score."""
    return limits[band_key(final_e)]


# ---------------------------------------------------------------------------
# Flag level
# ---------------------------------------------------------------------------

def flag_level(abs_dev: float, allowed: float) -> str:
    """Green when the deviation is within the allowed deviation, red when it is larger."""
    # Rounding removes float noise: 9.172 - 9.072 is 0.10000000000000142, which is still "0.1"
    return "green" if round(abs_dev, 6) <= allowed else "red"


# ---------------------------------------------------------------------------
# Core metric computation
# ---------------------------------------------------------------------------

def compute_all_metrics(db: Session) -> None:
    """Recompute all ScoreMetric rows from scratch."""
    limits = get_deviation_limits(db)

    # E-control is used only when it is switched on and every performance has a control score
    control_scores = control_scores_map(db) if control_active(db) else {}

    # Fetch all E-scores joined with performance data
    rows = (
        db.query(Score, Performance)
        .join(Performance, Score.performance_id == Performance.performance_id)
        .filter(Score.score_role == "E")
        .all()
    )

    # Load judge countries once
    from db.models import Judge
    judge_countries = {j.judge_id: j.country for j in db.query(Judge).all()}

    # Load gymnast countries via performances
    perf_gymnast_country: dict[str, str] = {}
    from db.models import Gymnast
    for perf in db.query(Performance).all():
        gyn = db.get(Gymnast, perf.gymnast_id)
        if gyn:
            perf_gymnast_country[perf.performance_id] = gyn.country

    for score, perf in rows:
        dev = score.e_score - perf.final_e
        abs_dev = abs(dev)
        allowed = allowed_deviation(perf.final_e, limits)
        fl = flag_level(abs_dev, allowed)

        ctrl_dev = ctrl_abs = ctrl_fl = None
        control_score = control_scores.get(perf.performance_id)
        if control_score is not None:
            ctrl_dev = score.e_score - control_score
            ctrl_abs = abs(ctrl_dev)
            ctrl_fl = flag_level(ctrl_abs, allowed)

        is_own = None
        j_country = judge_countries.get(score.judge_id)
        g_country = perf_gymnast_country.get(score.performance_id)
        if j_country and g_country:
            is_own = (j_country == g_country)

        # Check for existing metric row
        existing = (
            db.query(ScoreMetric)
            .filter_by(score_id=score.id)
            .first()
        )
        if existing:
            m = existing
        else:
            m = ScoreMetric(
                performance_id=score.performance_id,
                judge_id=score.judge_id,
                score_id=score.id,
            )
            db.add(m)

        m.deviation = dev
        m.abs_deviation = abs_dev
        m.flag_level = fl
        m.ctrl_deviation = ctrl_dev
        m.ctrl_abs_deviation = ctrl_abs
        m.ctrl_flag_level = ctrl_fl
        m.is_own_country = is_own
        m.rank_in_panel = score.panel_rank

    db.commit()


# ---------------------------------------------------------------------------
# Per-judge aggregate stats (returned as dict, not stored)
# ---------------------------------------------------------------------------

def judge_stats(judge_id: str, db: Session, competition_id: Optional[str] = None) -> dict:
    """Compute per-judge aggregate statistics."""
    query = db.query(ScoreMetric).filter_by(judge_id=judge_id)
    if competition_id:
        # Filter via join on performance
        query = (
            query.join(Performance, ScoreMetric.performance_id == Performance.performance_id)
            .filter(Performance.competition_id == competition_id)
        )

    metrics = query.all()
    if not metrics:
        return {}

    devs = np.array([m.deviation for m in metrics if m.deviation is not None])
    abs_devs = np.array([m.abs_deviation for m in metrics if m.abs_deviation is not None])
    ctrl_devs = np.array([m.ctrl_deviation for m in metrics if m.ctrl_deviation is not None])
    ranks = np.array([m.rank_in_panel for m in metrics if m.rank_in_panel is not None])
    flags = [m.flag_level for m in metrics if m.flag_level]
    n_total = len(devs)

    n_green = flags.count("green")
    n_red = flags.count("red")

    n_highest = int((ranks == 1).sum()) if len(ranks) else 0
    n_lowest = int((ranks == max(ranks.max() if len(ranks) else 7, 7)).sum()) if len(ranks) else 0

    stats: dict = {
        "judge_id": judge_id,
        "n_scores": n_total,
        "mean_signed_dev": float(devs.mean()) if n_total else None,
        "mean_abs_dev": float(abs_devs.mean()) if n_total else None,
        "rmse": float(np.sqrt((devs**2).mean())) if n_total else None,
        "std_dev": float(devs.std(ddof=1)) if n_total > 1 else None,
        "pct_green": n_green / n_total if n_total else None,
        "pct_red": n_red / n_total if n_total else None,
        "pct_highest": n_highest / n_total if n_total else None,
        "pct_lowest": n_lowest / n_total if n_total else None,
        "n_ctrl": len(ctrl_devs),
        "mean_ctrl_dev": float(ctrl_devs.mean()) if len(ctrl_devs) else None,
        "pct_within_03_ctrl": float((np.abs(ctrl_devs) <= 0.3).mean()) if len(ctrl_devs) else None,
    }
    return stats


def load_scores_df(db: Session, competition_id: Optional[str] = None) -> pd.DataFrame:
    """Return a flat DataFrame of all E-scores joined with metadata."""
    from db.models import Judge, Gymnast, Competition

    q = (
        db.query(
            Score.performance_id,
            Score.judge_id,
            Score.panel_position,
            Score.e_score,
            Score.panel_rank,
            ScoreMetric.deviation,
            ScoreMetric.abs_deviation,
            ScoreMetric.flag_level,
            ScoreMetric.ctrl_deviation,
            ScoreMetric.ctrl_abs_deviation,
            ScoreMetric.ctrl_flag_level,
            ScoreMetric.is_own_country,
            ScoreMetric.anomaly_z,
            ScoreMetric.anomaly_flag,
            Performance.competition_id,
            Performance.round,
            Performance.apparatus,
            Performance.gymnast_id,
            Performance.final_e,
            ControlScore.control_score,
            Performance.competition_date,
            Judge.name.label("judge_name"),
            Judge.country.label("judge_country"),
            Gymnast.name.label("gymnast_name"),
            Gymnast.country.label("gymnast_country"),
        )
        .join(ScoreMetric, Score.id == ScoreMetric.score_id, isouter=True)
        .join(Performance, Score.performance_id == Performance.performance_id)
        .join(ControlScore, ControlScore.performance_id == Performance.performance_id, isouter=True)
        .join(Judge, Score.judge_id == Judge.judge_id)
        .join(Gymnast, Performance.gymnast_id == Gymnast.gymnast_id)
        .filter(Score.score_role == "E")
    )

    if competition_id:
        q = q.filter(Performance.competition_id == competition_id)

    rows = q.all()
    cols = [
        "performance_id", "judge_id", "panel_position", "e_score", "panel_rank",
        "deviation", "abs_deviation", "flag_level",
        "ctrl_deviation", "ctrl_abs_deviation", "ctrl_flag_level",
        "is_own_country", "anomaly_z", "anomaly_flag",
        "competition_id", "round", "apparatus", "gymnast_id", "final_e",
        "control_score", "competition_date",
        "judge_name", "judge_country", "gymnast_name", "gymnast_country",
    ]
    df = pd.DataFrame(rows, columns=cols)
    # How many judges of the panel gave the same score (1 = nobody else did)
    df["panel_tie"] = df.groupby(["performance_id", "e_score"])["e_score"].transform("size")
    if not control_active(db):
        # E-control is off (or not available for every performance): nothing downstream may use it
        df["control_score"] = None
        df["ctrl_deviation"] = None
        df["ctrl_abs_deviation"] = None
        df["ctrl_flag_level"] = None
    return _apply_anomaly_overrides(db, df)


def _apply_anomaly_overrides(db: Session, df: pd.DataFrame) -> pd.DataFrame:
    """Add reviewer-override columns; anomaly_flag becomes the effective (post-review) status.

    anomaly_flag_default keeps the system-computed status.
    """
    from db.models import AnomalyOverride

    ov = pd.DataFrame(
        [(o.performance_id, o.judge_id, o.status, o.note, o.reviewed_by)
         for o in db.query(AnomalyOverride).all()],
        columns=["performance_id", "judge_id", "override_status", "override_note", "override_by"],
    )
    df = df.rename(columns={"anomaly_flag": "anomaly_flag_default"})
    df = df.merge(ov, on=["performance_id", "judge_id"], how="left")
    has_override = df["override_status"].notna()
    effective = df["override_status"].where(df["override_status"] != "none", None)
    df["anomaly_flag"] = df["anomaly_flag_default"].where(~has_override, effective)
    return df
