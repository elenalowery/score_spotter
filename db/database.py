"""Database engine, session factory, and helpers.

Inside a running Streamlit app every browser session gets its own private in-memory SQLite database
(see `current_engine`). Nothing is shared between users and nothing survives the session.
Outside Streamlit (tests, scripts) the engine built from `DATABASE_URL` is used.
"""
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from db.models import Base

_DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./judge_audit.db")
_SESSION_ENGINE_KEY = "_session_db_engine"

engine = create_engine(
    _DATABASE_URL,
    connect_args={"check_same_thread": False} if _DATABASE_URL.startswith("sqlite") else {},
    echo=False,
)

# Enable WAL mode for SQLite (safe multi-reader, single-writer concurrency)
if _DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_wal_mode(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA journal_mode=WAL")
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _new_session_engine() -> Engine:
    """A private in-memory SQLite database. StaticPool keeps one connection, so the data stays visible."""
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    @event.listens_for(eng, "connect")
    def _enable_foreign_keys(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=eng)
    return eng


def current_engine() -> Engine:
    """The engine for the running Streamlit session, or the `DATABASE_URL` engine outside Streamlit."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx(suppress_warning=True) is None:
            return engine
        import streamlit as st
    except ImportError:
        return engine
    eng = st.session_state.get(_SESSION_ENGINE_KEY)
    if eng is None:
        eng = st.session_state[_SESSION_ENGINE_KEY] = _new_session_engine()
    return eng


def init_db() -> None:
    """Create all tables if they do not exist."""
    Base.metadata.create_all(bind=current_engine())


def get_db() -> Session:
    """Dependency-style helper: yields a session and closes it afterward."""
    db = get_session()
    try:
        yield db
    finally:
        db.close()


def get_session() -> Session:
    """Return a plain session (for non-generator contexts)."""
    return SessionLocal(bind=current_engine())


def rebuild_metrics(db: Session) -> None:
    """Drop and recompute all score_metrics rows."""
    from core.metrics import compute_all_metrics  # lazy import to avoid circular
    db.execute(text("DELETE FROM score_metrics"))
    db.commit()
    compute_all_metrics(db)


# ---------------------------------------------------------------------------
# Data management helpers (used by the "Manage competition data" page)
# ---------------------------------------------------------------------------

SAMPLE_AUTOLOAD_KEY = "sample_autoload"


def get_setting(db: Session, key: str, default: str | None = None) -> str | None:
    from db.models import Settings
    row = db.query(Settings).filter_by(key=key).first()
    return row.value if row else default


def set_setting(db: Session, key: str, value: str) -> None:
    from db.models import Settings
    row = db.query(Settings).filter_by(key=key).first()
    if row is None:
        db.add(Settings(key=key, value=value))
    else:
        row.value = value
    db.commit()


def data_summary(db: Session) -> dict:
    """Counts of what is currently loaded."""
    from db.models import Competition, ControlScore, Gymnast, Judge, Performance, Score, ScoreMetric
    return {
        "competitions": db.query(Competition).count(),
        "performances": db.query(Performance).count(),
        "judges": db.query(Judge).count(),
        "gymnasts": db.query(Gymnast).count(),
        "scores": db.query(Score).count(),
        "control_scores": db.query(ControlScore).count(),
        "analyzed": db.query(ScoreMetric).count(),
    }


def clear_all_data(db: Session, user: dict | None = None) -> dict:
    """Delete all competition data (scores, results of analysis, reviewer overrides, import history).

    Users, settings and the activity log are kept. Turns off the automatic loading of the
    bundled sample data so that cleared data stays cleared.
    """
    from db.models import (
        AnomalyOverride, AuditLog, Competition, ControlScore, Gymnast, Import, Judge,
        Performance, Score, ScoreMetric,
    )
    before = data_summary(db)
    # Children before parents (foreign keys)
    for model in (
        AnomalyOverride, ScoreMetric, Score, ControlScore, Performance, Gymnast, Judge, Competition, Import,
    ):
        db.query(model).delete(synchronize_session=False)
    user = user or {}
    db.add(AuditLog(
        user_id=user.get("id"), action="clear_data",
        detail=f"{user.get('name', '?')}: cleared {before['scores']} scores in {before['competitions']} competition(s)",
    ))
    db.commit()
    set_setting(db, SAMPLE_AUTOLOAD_KEY, "off")
    return before


def refresh_stale_flags(db: Session) -> bool:
    """Recompute the analysis when stored flags come from the old three-level (yellow) logic.

    Flags are stored with each score, so a database created before the per-range allowed deviations
    would otherwise keep showing yellow scores that no page or report knows about. Returns True if it ran.
    """
    from db.models import ScoreMetric
    if db.query(ScoreMetric).filter(ScoreMetric.flag_level == "amber").first() is None:
        return False
    run_analysis(db)
    return True


def run_analysis(db: Session) -> dict:
    """Recompute metrics and anomaly flags for all loaded data."""
    from core.anomalies import compute_anomalies
    from db.models import ScoreMetric
    rebuild_metrics(db)
    compute_anomalies(db)
    return {
        "scores_analyzed": db.query(ScoreMetric).count(),
        "anomalies": db.query(ScoreMetric).filter(ScoreMetric.anomaly_flag.in_(["review", "strong"])).count(),
    }
