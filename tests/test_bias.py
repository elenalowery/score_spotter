"""Tests for core/bias.py."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
import pandas as pd
from core.bias import bootstrap_ci, permutation_test, home_bias_for_judge


def test_bootstrap_ci_positive_bias():
    rng = np.random.default_rng(0)
    own = np.array([0.5, 0.4, 0.6, 0.45, 0.55])
    other = np.array([0.1, 0.05, 0.15, 0.08, 0.12])
    lo, hi = bootstrap_ci(own, other, n_boot=500, rng=rng)
    # Clearly positive bias → CI should be well above 0
    assert lo > 0.1
    assert hi > lo


def test_bootstrap_ci_no_bias():
    rng = np.random.default_rng(0)
    own = np.array([0.1, 0.12, 0.09, 0.11, 0.10])
    other = np.array([0.1, 0.12, 0.09, 0.11, 0.10])
    lo, hi = bootstrap_ci(own, other, n_boot=500, rng=rng)
    # No bias → CI should straddle 0
    assert lo < 0.01 and hi > -0.01


def test_permutation_test_significant():
    rng = np.random.default_rng(42)
    own = np.array([0.6, 0.55, 0.65, 0.58, 0.62])
    other = np.array([0.05, 0.08, 0.03, 0.06, 0.07])
    p = permutation_test(own, other, n_perm=1000, rng=rng)
    assert p < 0.05


def test_permutation_test_not_significant():
    rng = np.random.default_rng(42)
    own = np.array([0.10, 0.12, 0.09])
    other = np.array([0.11, 0.10, 0.12])
    p = permutation_test(own, other, n_perm=1000, rng=rng)
    assert p > 0.10


def test_home_bias_for_judge_structure():
    df = pd.DataFrame({
        "judge_id": ["J1"] * 10,
        "competition_id": ["C1"] * 10,
        "deviation": [0.5, 0.4, 0.6, 0.45, 0.55, 0.1, 0.05, 0.15, 0.08, 0.12],
        "is_own_country": [True, True, True, True, True, False, False, False, False, False],
        "ctrl_deviation": [None] * 10,
    })
    result = home_bias_for_judge("J1", df)
    assert result["n_own"] == 5
    assert result["n_other"] == 5
    assert result["home_bias_index"] is not None
    assert result["home_bias_index"] > 0.2
