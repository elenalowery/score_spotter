"""Tests for core/scoring.py."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from core.scoring import rank_scores, rank_label, dropped_mask, panel_summary
import pandas as pd


def test_rank_scores_basic():
    scores = [8.5, 9.0, 8.0, 8.3, 8.7, 8.1, 8.8]
    ranks = rank_scores(scores)
    # 9.0 is highest → rank 1
    assert ranks[1] == 1
    # 8.0 is lowest → rank 7
    assert ranks[2] == 7


def test_rank_scores_tie():
    scores = [8.0, 8.0, 8.5, 8.5, 7.5, 7.5, 8.2]
    ranks = rank_scores(scores)
    # Both 8.5 values should get rank 1
    assert ranks[2] == 1 and ranks[3] == 1
    # Both 7.5 values should get rank 5 (not 6 or 7 because of the tie logic)
    assert ranks[4] == ranks[5]


def test_rank_label():
    assert rank_label(1) == "highest"
    assert rank_label(6) == "lowest"
    assert rank_label(4) == "rank 4"
    assert rank_label(2) == "rank 2"  # on a panel of 6 only the highest and lowest are dropped


def test_dropped_mask():
    # Panel of 6: highest and lowest dropped, middle four count
    assert dropped_mask([1, 2, 3, 4, 5, 6]) == [True, False, False, False, False, True]
    # Larger panel of 7: two at each end are dropped
    assert dropped_mask([1, 2, 3, 4, 5, 6, 7], n=7) == [True, True, False, False, False, True, True]


def test_panel_summary():
    import numpy as np
    df = pd.DataFrame({"e_score": [8.0, 8.5, 9.0, 7.5, 8.2, 8.8, 8.3]})
    s = panel_summary(df)
    assert s["min"] == 7.5
    assert s["max"] == 9.0
    assert abs(s["range"] - 1.5) < 0.001
    assert abs(s["mean"] - np.mean([8.0, 8.5, 9.0, 7.5, 8.2, 8.8, 8.3])) < 0.001


def test_counting_scores_tied_scores_count():
    # 9.5, 9.5, 9.5, 9.4, 9.3, 9.3: only the 9.4 is neither highest nor lowest, but tied scores still count
    from app.figures import fig_counting_scores
    scores = [9.5, 9.5, 9.5, 9.4, 9.3, 9.3]
    ranks = rank_scores(scores)
    df = pd.DataFrame({"e_score": scores, "panel_rank": ranks, "performance_id": "p1"})
    df["panel_tie"] = df.groupby(["performance_id", "e_score"])["e_score"].transform("size")
    fig = fig_counting_scores(df)
    assert [t.x[0] for t in fig.data] == ["Counted"]
    assert fig.data[0].y[0] == 6
    # A unique highest and lowest score are still dropped
    scores = [9.6, 9.5, 9.5, 9.4, 9.3, 9.2]
    df = pd.DataFrame({"e_score": scores, "panel_rank": rank_scores(scores), "performance_id": "p1"})
    df["panel_tie"] = df.groupby(["performance_id", "e_score"])["e_score"].transform("size")
    counts = {t.x[0]: t.y[0] for t in fig_counting_scores(df).data}
    assert counts == {"Counted": 4, "Highest (dropped)": 1, "Lowest (dropped)": 1}
