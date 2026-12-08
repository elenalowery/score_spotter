"""Reviewer overrides of anomaly status (save / reset), with activity logging."""
from __future__ import annotations

from typing import Iterable, Optional

from sqlalchemy.orm import Session

from db.models import AnomalyOverride, AuditLog

# Stored status -> label shown to reviewers
STATUS_LABELS = {"none": "Not an anomaly", "review": "Review", "strong": "Strong"}
LABEL_TO_STATUS = {v: k for k, v in STATUS_LABELS.items()}
DEFAULT_LABEL = "System default"


def _log(db: Session, user: dict, action: str, detail: str) -> None:
    db.add(AuditLog(user_id=user.get("id"), action=action, detail=f"{user.get('name', '?')}: {detail}"))


def save_override(
    db: Session, performance_id: str, judge_id: str, status: str, note: Optional[str], user: dict,
) -> None:
    """Create or update the reviewer override for one judge score."""
    if status not in STATUS_LABELS:
        raise ValueError(f"Invalid override status: {status}")
    row = (
        db.query(AnomalyOverride)
        .filter_by(performance_id=performance_id, judge_id=judge_id)
        .first()
    )
    if row is None:
        row = AnomalyOverride(performance_id=performance_id, judge_id=judge_id, status=status)
        db.add(row)
    row.status = status
    row.note = (note or "").strip() or None
    row.reviewed_by = user.get("name")
    _log(db, user, "anomaly_override", f"{judge_id} / {performance_id} -> {status}")
    db.commit()


def reset_overrides(
    db: Session, judge_id: str, performance_ids: Iterable[str], user: dict,
) -> int:
    """Delete overrides so the scores return to the system default. Returns rows removed."""
    n = (
        db.query(AnomalyOverride)
        .filter(AnomalyOverride.judge_id == judge_id, AnomalyOverride.performance_id.in_(list(performance_ids)))
        .delete(synchronize_session=False)
    )
    if n:
        _log(db, user, "anomaly_reset", f"{judge_id}: {n} override(s) reset to system default")
    db.commit()
    return n
