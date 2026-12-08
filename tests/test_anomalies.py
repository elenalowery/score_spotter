"""Tests for core/anomalies.py — robust_z and _detect_runs."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from core.anomalies import robust_z, _detect_runs


def test_robust_z_outlier():
    values = np.array([0.1, 0.2, 0.15, 0.18, 0.12, 0.22, -0.4])
    z = robust_z(values[:-1], -0.4)
    assert z is not None and z > 2.5


def test_robust_z_normal():
    # 0.20 is close to median of [0.1, 0.15, 0.18, 0.12] → small z-score, below review threshold
    values = np.array([0.1, 0.15, 0.18, 0.12])
    z = robust_z(values, 0.14)
    assert z is not None and z < 2.5


def test_robust_z_zero_mad():
    # All same values → MAD = 0 → return None
    values = np.array([0.3, 0.3, 0.3, 0.3])
    z = robust_z(values, 0.3)
    assert z is None


def test_detect_runs_flagged():
    devs = np.array([0.1] * 8)  # 8 consecutive above center 0
    flags = _detect_runs(devs, center=0.0, run_length=7)
    assert all(f == 1 for f in flags)


def test_detect_runs_no_run():
    # Alternating sign → no run of 7
    devs = np.array([0.1, -0.1, 0.1, -0.1, 0.1, -0.1, 0.1])
    flags = _detect_runs(devs, center=0.0, run_length=7)
    assert all(f == 0 for f in flags)
