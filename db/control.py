"""E-control: coverage of the loaded data and the on/off setting.

E-control is all or nothing. It can be used in the analysis only when every loaded performance
has a control score, and only while the setting is on. The setting lives in the database.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

import config
from db.models import ControlScore, Gymnast, Performance, Settings

CONTROL_ENABLED_KEY = "control_enabled"


def control_coverage(db: Session) -> tuple[int, int]:
    """(performances with a control score, all performances)."""
    total = db.query(Performance).count()
    with_control = (
        db.query(ControlScore)
        .join(Performance, ControlScore.performance_id == Performance.performance_id)
        .count()
    )
    return with_control, total


def data_has_control(db: Session) -> bool:
    """True when data is loaded and every performance has a control score."""
    with_control, total = control_coverage(db)
    return total > 0 and with_control == total


def control_enabled(db: Session) -> bool:
    """The user's choice. On unless switched off; it only takes effect when the data has full coverage."""
    row = db.query(Settings).filter_by(key=CONTROL_ENABLED_KEY).first()
    return row is None or row.value != "off"


def set_control_enabled(db: Session, enabled: bool) -> None:
    from db.database import set_setting
    set_setting(db, CONTROL_ENABLED_KEY, "on" if enabled else "off")


def control_active(db: Session) -> bool:
    """True when E-control is used in the analysis: allowed by config, switched on, and available for every performance."""
    return config.CONTROL_ENABLED and control_enabled(db) and data_has_control(db)


def control_scores_map(db: Session) -> dict[str, float]:
    return {c.performance_id: c.control_score for c in db.query(ControlScore).all()}


def performances_without_control(db: Session) -> list[dict]:
    """Performances that have no control score, for showing what is missing."""
    rows = (
        db.query(Performance, Gymnast)
        .join(Gymnast, Performance.gymnast_id == Gymnast.gymnast_id)
        .outerjoin(ControlScore, ControlScore.performance_id == Performance.performance_id)
        .filter(ControlScore.performance_id.is_(None))
        .order_by(Performance.performance_id)
        .all()
    )
    return [
        {
            "performance_id": p.performance_id,
            "gymnast": g.name,
            "apparatus": p.apparatus,
            "round": p.round,
        }
        for p, g in rows
    ]
