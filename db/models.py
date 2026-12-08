"""SQLAlchemy database models for ScoreSpotter."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Users and access
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    email = Column(String(200), nullable=False, unique=True)
    password_hash = Column(String(200), nullable=True)   # None if OIDC only
    role = Column(String(20), nullable=False, default="reviewer")  # admin/reviewer/viewer
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    audit_logs = relationship("AuditLog", back_populates="user")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(100), nullable=False)   # import, settings_change, report_gen
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="audit_logs")


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

class Competition(Base):
    __tablename__ = "competitions"

    competition_id = Column(String(50), primary_key=True)
    name = Column(String(200), nullable=True)
    date = Column(String(10), nullable=False)   # YYYY-MM-DD as text (SQLite compatible)

    performances = relationship("Performance", back_populates="competition")


class Gymnast(Base):
    __tablename__ = "gymnasts"

    gymnast_id = Column(String(50), primary_key=True)
    name = Column(String(200), nullable=False)
    country = Column(String(3), nullable=False)

    performances = relationship("Performance", back_populates="gymnast")


class Judge(Base):
    __tablename__ = "judges"

    judge_id = Column(String(50), primary_key=True)
    name = Column(String(200), nullable=False)
    country = Column(String(3), nullable=False)

    scores = relationship("Score", back_populates="judge")
    metrics = relationship("ScoreMetric", back_populates="judge")


# ---------------------------------------------------------------------------
# Import tracking
# ---------------------------------------------------------------------------

class Import(Base):
    __tablename__ = "imports"

    import_id = Column(Integer, primary_key=True)
    filename = Column(String(500), nullable=False)
    sha256 = Column(String(64), nullable=False, unique=True)
    imported_at = Column(DateTime, default=datetime.utcnow)
    imported_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    rows_ok = Column(Integer, nullable=False, default=0)
    rows_rejected = Column(Integer, nullable=False, default=0)
    notes = Column(Text, nullable=True)

    scores = relationship("Score", back_populates="import_record")


# ---------------------------------------------------------------------------
# Core scoring tables
# ---------------------------------------------------------------------------

class Performance(Base):
    __tablename__ = "performances"

    performance_id = Column(String(200), primary_key=True)
    competition_id = Column(String(50), ForeignKey("competitions.competition_id"), nullable=False)
    round = Column(String(100), nullable=False)
    apparatus = Column(String(100), nullable=False)
    gymnast_id = Column(String(50), ForeignKey("gymnasts.gymnast_id"), nullable=False)
    final_e = Column(Float, nullable=False)           # provided in CSV
    competition_date = Column(String(10), nullable=True)

    competition = relationship("Competition", back_populates="performances")
    gymnast = relationship("Gymnast", back_populates="performances")
    scores = relationship("Score", back_populates="performance")
    metrics = relationship("ScoreMetric", back_populates="performance")
    control = relationship("ControlScore", back_populates="performance", uselist=False)


class ControlScore(Base):
    """The optional E-control score of a performance (at most one), imported from its own file."""
    __tablename__ = "control_scores"

    performance_id = Column(String(200), ForeignKey("performances.performance_id"), primary_key=True)
    control_score = Column(Float, nullable=False)
    import_id = Column(Integer, ForeignKey("imports.import_id"), nullable=True)

    performance = relationship("Performance", back_populates="control")


class Score(Base):
    __tablename__ = "scores"

    id = Column(Integer, primary_key=True)
    performance_id = Column(String(200), ForeignKey("performances.performance_id"), nullable=False)
    judge_id = Column(String(50), ForeignKey("judges.judge_id"), nullable=False)
    panel_position = Column(String(10), nullable=False)   # E1-E6
    score_role = Column(String(10), nullable=False)        # always E (E-control scores are in control_scores)
    e_score = Column(Float, nullable=False)
    panel_rank = Column(Integer, nullable=True)            # 1=highest, 6=lowest within E scores
    import_id = Column(Integer, ForeignKey("imports.import_id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("performance_id", "panel_position", name="uq_perf_position"),
        Index("ix_scores_judge", "judge_id"),
        Index("ix_scores_performance", "performance_id"),
    )

    performance = relationship("Performance", back_populates="scores")
    judge = relationship("Judge", back_populates="scores")
    import_record = relationship("Import", back_populates="scores")
    metric = relationship("ScoreMetric", back_populates="score", uselist=False)


class ScoreMetric(Base):
    """Derived, rebuildable metrics — one row per judge E-score."""
    __tablename__ = "score_metrics"

    id = Column(Integer, primary_key=True)
    performance_id = Column(String(200), ForeignKey("performances.performance_id"), nullable=False)
    judge_id = Column(String(50), ForeignKey("judges.judge_id"), nullable=False)
    score_id = Column(Integer, ForeignKey("scores.id"), nullable=False, unique=True)

    # Deviation from final E score
    deviation = Column(Float, nullable=True)          # judge - final (signed)
    abs_deviation = Column(Float, nullable=True)
    flag_level = Column(String(10), nullable=True)    # green / red

    # Deviation from control score (when available)
    ctrl_deviation = Column(Float, nullable=True)
    ctrl_abs_deviation = Column(Float, nullable=True)
    ctrl_flag_level = Column(String(10), nullable=True)

    is_own_country = Column(Boolean, nullable=True)
    rank_in_panel = Column(Integer, nullable=True)    # 1=highest, 6=lowest
    anomaly_z = Column(Float, nullable=True)
    anomaly_flag = Column(String(20), nullable=True)  # None / review / strong

    __table_args__ = (
        Index("ix_metrics_judge", "judge_id"),
        Index("ix_metrics_performance", "performance_id"),
    )

    performance = relationship("Performance", back_populates="metrics")
    judge = relationship("Judge", back_populates="metrics")
    score = relationship("Score", back_populates="metric")


class AnomalyOverride(Base):
    """Reviewer decision that replaces the system anomaly status for one judge score.

    Stored separately from score_metrics so it survives metric rebuilds and re-imports.
    Deleting the row resets the score to the system default.
    """
    __tablename__ = "anomaly_overrides"

    id = Column(Integer, primary_key=True)
    performance_id = Column(String(200), nullable=False)
    judge_id = Column(String(50), nullable=False)
    status = Column(String(10), nullable=False)        # none / review / strong
    note = Column(Text, nullable=True)
    reviewed_by = Column(String(200), nullable=True)
    reviewed_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("performance_id", "judge_id", name="uq_override_perf_judge"),
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)
    key = Column(String(100), nullable=False, unique=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)
