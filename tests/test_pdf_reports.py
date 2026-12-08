"""Tests for the Event and Judge PDF reports."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Base
from db.importer import import_csv
from config import DEVIATION_BANDS
from db.database import run_analysis
from core.metrics import load_scores_df, judge_stats
from core.bias import home_bias_for_judge
from app.figures import fig_score_distribution, overview_kpis
from reports.pdf import build_event_report, build_judge_report, _clean

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "data", "templates", "sample_mens_5_records.csv")
THRESHOLDS = {key: default for key, _, _, default in DEVIATION_BANDS}


@pytest.fixture(scope="module")
def loaded():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    db = sessionmaker(bind=eng)()
    with open(SAMPLE, "rb") as f:
        import_csv(f.read(), "m.csv", db, require_full_panel=True)
    run_analysis(db)
    df = load_scores_df(db)
    yield db, df
    db.close()


def test_event_report_is_a_pdf(loaded):
    _, df = loaded
    event = df["apparatus"].iloc[0]
    pdf = build_event_report(df[df["apparatus"] == event], event, "Test Competition", THRESHOLDS)
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000


def test_judge_report_is_a_pdf_with_comments(loaded):
    db, df = loaded
    jid = df["judge_id"].iloc[0]
    stats = judge_stats(jid, db)
    bias = home_bias_for_judge(jid, df)
    pdf = build_judge_report(
        df, jid, df["apparatus"].iloc[0], "Test Competition", THRESHOLDS, stats, bias,
        {"details": "Looks steady.", "anomalies": "", "bias": "No concerns."},
    )
    assert pdf.startswith(b"%PDF") and len(pdf) > 1000


def test_score_distribution_counts_every_score_once(loaded):
    _, df = loaded
    fig = fig_score_distribution(df)
    assert list(fig.data[0].x) == [label for _, label, _, _ in DEVIATION_BANDS]
    assert sum(fig.data[0].y) == len(df)


def test_score_distribution_of_no_scores_is_all_zero(loaded):
    _, df = loaded
    assert sum(fig_score_distribution(df.iloc[0:0]).data[0].y) == 0


def test_kpis_have_no_yellow(loaded):
    _, df = loaded
    assert [label for label, _ in overview_kpis(df)] == ["Performances", "Scores", "Red", "Anomalies", "E-control Coverage"]


def test_clean_removes_emoji_and_markdown():
    assert _clean("**Hi** ✅ there") == "Hi there"
    assert "sigma" in _clean("σ")
