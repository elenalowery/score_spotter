"""Tests for reviewer anomaly overrides."""
import pandas as pd

from core.metrics import _apply_anomaly_overrides
from core.overrides import save_override, reset_overrides
from db.models import AnomalyOverride, AuditLog

USER = {"id": None, "name": "Tester"}


def _vals(series):
    """Series -> list with missing values as None."""
    return [None if pd.isna(v) else v for v in series]


def _scores():
    return pd.DataFrame({
        "performance_id": ["P1", "P2", "P3"],
        "judge_id": ["J1", "J1", "J1"],
        "anomaly_flag": ["strong", "review", None],
    })


def test_no_overrides_keeps_system_flag(db):
    out = _apply_anomaly_overrides(db, _scores())
    assert _vals(out["anomaly_flag"]) == ["strong", "review", None]
    assert _vals(out["anomaly_flag_default"]) == ["strong", "review", None]


def test_override_replaces_effective_flag_and_reset_restores(db):
    save_override(db, "P1", "J1", "none", "looks fine", USER)
    save_override(db, "P3", "J1", "review", None, USER)

    out = _apply_anomaly_overrides(db, _scores())
    assert pd.isna(out["anomaly_flag"].iloc[0])        # dismissed
    assert out["anomaly_flag"].iloc[2] == "review"     # raised by reviewer
    assert _vals(out["anomaly_flag_default"]) == ["strong", "review", None]  # default untouched
    assert out["override_note"].iloc[0] == "looks fine"

    assert reset_overrides(db, "J1", ["P1", "P3"], USER) == 2
    out = _apply_anomaly_overrides(db, _scores())
    assert _vals(out["anomaly_flag"]) == ["strong", "review", None]


def test_save_updates_existing_row_and_logs(db):
    save_override(db, "P2", "J1", "strong", "a", USER)
    save_override(db, "P2", "J1", "none", "b", USER)
    rows = db.query(AnomalyOverride).filter_by(performance_id="P2", judge_id="J1").all()
    assert len(rows) == 1 and rows[0].status == "none" and rows[0].note == "b"
    assert db.query(AuditLog).filter_by(action="anomaly_override").count() >= 2
    reset_overrides(db, "J1", ["P2"], USER)
