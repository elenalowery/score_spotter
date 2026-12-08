"""Tests for core/metrics.py: allowed deviation per score range and flag logic."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from config import DEVIATION_BANDS
from core.metrics import (
    allowed_deviation, band_key, compute_all_metrics, flag_level, get_deviation_limits, limit_setting_key,
)
from db.database import refresh_stale_flags, run_analysis, set_setting
from db.importer import import_csv
from db.models import Base, Score, ScoreMetric

DEFAULT_LIMITS = {key: default for key, _, _, default in DEVIATION_BANDS}


@pytest.fixture
def fresh_db():
    """Own database per test, because these tests save settings and import data."""
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


# ---------------------------------------------------------------------------
# Score range lookup
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("score, expected", [
    (10.0, "9_8"), (9.8, "9_8"),
    (9.799, "9_5"), (9.775, "9_5"), (9.5, "9_5"),
    (9.499, "9_0"), (9.475, "9_0"), (9.0, "9_0"),
    (8.999, "8_0"), (8.975, "8_0"), (8.0, "8_0"),
    (7.999, "below_8"), (5.0, "below_8"), (0.0, "below_8"),
])
def test_band_key_boundaries(score, expected):
    assert band_key(score) == expected


@pytest.mark.parametrize("score, expected", [
    (9.9, 0.1), (9.6, 0.2), (9.2, 0.2), (8.5, 0.3), (7.0, 0.7),
])
def test_allowed_deviation_defaults(score, expected):
    assert allowed_deviation(score, DEFAULT_LIMITS) == expected


def test_default_limits_match_the_specification():
    assert [(label, default) for _, label, _, default in DEVIATION_BANDS] == [
        ("9.800–10.000", 0.1), ("9.500–9.775", 0.2), ("9.000–9.475", 0.2),
        ("8.000–8.975", 0.3), ("Below 8.000", 0.7),
    ]


# ---------------------------------------------------------------------------
# Flag level: green within the allowed deviation, red above it
# ---------------------------------------------------------------------------

def test_flag_level_green_up_to_and_including_the_allowed_deviation():
    assert flag_level(0.0, 0.2) == "green"
    assert flag_level(0.2, 0.2) == "green"


def test_flag_level_red_above_the_allowed_deviation():
    assert flag_level(0.21, 0.2) == "red"
    assert flag_level(1.0, 0.2) == "red"


def test_flag_level_ignores_float_noise():
    # 9.172 - 9.072 is 0.10000000000000142 in floating point, which is still a deviation of 0.1
    assert flag_level(abs(9.172 - 9.072), 0.1) == "green"


def test_flag_level_is_never_yellow():
    assert {flag_level(d / 100, 0.3) for d in range(0, 200)} == {"green", "red"}


# ---------------------------------------------------------------------------
# Saved limits
# ---------------------------------------------------------------------------

def test_limits_default_when_nothing_is_saved(fresh_db):
    assert get_deviation_limits(fresh_db) == DEFAULT_LIMITS


def test_saved_limit_overrides_only_its_own_range(fresh_db):
    set_setting(fresh_db, limit_setting_key("9_5"), "0.35")
    limits = get_deviation_limits(fresh_db)
    assert limits["9_5"] == 0.35
    assert {k: v for k, v in limits.items() if k != "9_5"} == {k: v for k, v in DEFAULT_LIMITS.items() if k != "9_5"}


# ---------------------------------------------------------------------------
# Flags use the range of the final score when the metrics are built
# ---------------------------------------------------------------------------

def _csv(scores, final):
    """A valid 6-judge performance with the given E-scores and final E score."""
    rows = [
        "competition_id,competition_date,round,apparatus,performance_id,gymnast_id,"
        "gymnast_name,gymnast_country,judge_id,judge_name,judge_country,"
        "panel_position,score_role,e_score,final_e_score",
    ]
    for i, score in enumerate(scores, start=1):
        rows.append(
            f"TEST,2025-01-01,Qualification,Floor,PERF001,G001,Gymnast One,USA,"
            f"J{i},Judge {i},GBR,E{i},E,{score:.3f},{final:.3f}"
        )
    return "\n".join(rows).encode("utf-8")


def _flags(db):
    rows = db.query(Score.e_score, ScoreMetric.flag_level).join(ScoreMetric, ScoreMetric.score_id == Score.id).all()
    return {round(s, 3): f for s, f in rows}


def test_flags_follow_the_range_of_the_final_score(fresh_db):
    # Final score 8.3 is in the 8.000 range (limit 0.3), whatever the range of the judge's own score
    import_csv(_csv([8.600, 8.000, 7.800, 8.300, 8.300, 8.300], final=8.300), "a.csv", fresh_db, require_full_panel=True)
    compute_all_metrics(fresh_db)
    flags = _flags(fresh_db)
    assert flags[8.6] == "green"      # deviation 0.30, limit 0.3
    assert flags[8.0] == "green"      # deviation 0.30, limit 0.3
    assert flags[7.8] == "red"        # deviation 0.50, limit 0.3 (not 0.7 of the judge's own range)


def test_final_score_below_the_lowest_range_uses_its_limit(fresh_db):
    # Final score 7.5 is in the "below 8.000" range (limit 0.7), even for a judge's score of 8.1
    import_csv(_csv([8.100, 7.000, 7.500, 7.500, 7.500, 8.300], final=7.500), "b.csv", fresh_db, require_full_panel=True)
    compute_all_metrics(fresh_db)
    flags = _flags(fresh_db)
    assert flags[8.1] == "green"      # deviation 0.60, limit 0.7
    assert flags[7.0] == "green"      # deviation 0.50, limit 0.7
    assert flags[8.3] == "red"        # deviation 0.80, limit 0.7


def test_refresh_stale_flags_recomputes_old_yellow_flags(fresh_db):
    import_csv(_csv([9.900, 9.900, 9.900, 9.900, 9.900, 9.700], final=9.800), "d.csv", fresh_db, require_full_panel=True)
    assert refresh_stale_flags(fresh_db) is False          # nothing analysed yet, nothing stale
    run_analysis(fresh_db)
    assert refresh_stale_flags(fresh_db) is False          # current flags are left alone
    fresh_db.query(ScoreMetric).update({"flag_level": "amber"})  # what a pre-change database contains
    fresh_db.commit()
    assert refresh_stale_flags(fresh_db) is True
    assert {m.flag_level for m in fresh_db.query(ScoreMetric).all()} <= {"green", "red"}


def test_changing_a_limit_changes_the_flags_after_recalculation(fresh_db):
    import_csv(_csv([9.900, 9.900, 9.900, 9.900, 9.900, 9.700], final=9.800), "c.csv", fresh_db, require_full_panel=True)
    compute_all_metrics(fresh_db)
    assert _flags(fresh_db)[9.9] == "green"            # deviation 0.1, limit 0.1
    set_setting(fresh_db, limit_setting_key("9_8"), "0.05")
    compute_all_metrics(fresh_db)
    assert _flags(fresh_db)[9.9] == "red"              # deviation 0.1, limit now 0.05
