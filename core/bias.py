"""Home-country bias analysis.

Metrics:
- Home bias index = mean dev(own) − mean dev(others), vs final score and vs control.
- Bootstrap 95% CI for the index.
- Permutation test p-value.
- Effect size label.
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats

from config import MIN_OWN_COUNTRY_FOR_BIAS


def _effect_size_label(d: float) -> str:
    ad = abs(d)
    if ad < 0.01:
        return "negligible"
    if ad < 0.2:
        return "small"
    if ad < 0.5:
        return "medium"
    return "large"


def bootstrap_ci(
    own_devs: np.ndarray,
    other_devs: np.ndarray,
    n_boot: int = 2000,
    alpha: float = 0.05,
    rng: Optional[np.random.Generator] = None,
) -> Tuple[float, float]:
    """Bootstrap 95% CI for (mean_own - mean_other)."""
    if rng is None:
        rng = np.random.default_rng(42)
    indices_own = rng.integers(0, len(own_devs), (n_boot, len(own_devs)))
    indices_other = rng.integers(0, len(other_devs), (n_boot, len(other_devs)))
    diffs = own_devs[indices_own].mean(axis=1) - other_devs[indices_other].mean(axis=1)
    lo = np.percentile(diffs, 100 * alpha / 2)
    hi = np.percentile(diffs, 100 * (1 - alpha / 2))
    return float(lo), float(hi)


def permutation_test(
    own_devs: np.ndarray,
    other_devs: np.ndarray,
    n_perm: int = 5000,
    rng: Optional[np.random.Generator] = None,
) -> float:
    """Two-sided permutation test. Returns p-value."""
    if rng is None:
        rng = np.random.default_rng(42)
    observed = own_devs.mean() - other_devs.mean()
    combined = np.concatenate([own_devs, other_devs])
    n_own = len(own_devs)
    count = 0
    for _ in range(n_perm):
        rng.shuffle(combined)
        diff = combined[:n_own].mean() - combined[n_own:].mean()
        if abs(diff) >= abs(observed):
            count += 1
    return count / n_perm


def home_bias_for_judge(
    judge_id: str,
    df: pd.DataFrame,  # full scores DataFrame from metrics.load_scores_df
    competition_id: Optional[str] = None,
) -> dict:
    """Compute home bias statistics for one judge."""
    jdf = df[df["judge_id"] == judge_id].copy()
    if competition_id:
        jdf = jdf[jdf["competition_id"] == competition_id]

    own = jdf[jdf["is_own_country"] == True]["deviation"].dropna().values
    other = jdf[jdf["is_own_country"] == False]["deviation"].dropna().values

    result = {
        "judge_id": judge_id,
        "n_own": len(own),
        "n_other": len(other),
        "mean_dev_own": float(own.mean()) if len(own) else None,
        "mean_dev_other": float(other.mean()) if len(other) else None,
        "home_bias_index": None,
        "ci_lo": None,
        "ci_hi": None,
        "p_value": None,
        "effect_size": None,
        "caution": len(own) < MIN_OWN_COUNTRY_FOR_BIAS,
        # vs control
        "n_own_ctrl": None,
        "n_other_ctrl": None,
        "mean_ctrl_dev_own": None,
        "mean_ctrl_dev_other": None,
        "home_bias_index_ctrl": None,
        "ci_lo_ctrl": None,
        "ci_hi_ctrl": None,
        "p_value_ctrl": None,
    }

    if len(own) >= 1 and len(other) >= 1:
        index = float(own.mean() - other.mean())
        result["home_bias_index"] = index
        ci_lo, ci_hi = bootstrap_ci(own, other)
        result["ci_lo"] = ci_lo
        result["ci_hi"] = ci_hi
        if len(own) >= 3 and len(other) >= 3:
            result["p_value"] = permutation_test(own, other)
        pooled_std = np.std(np.concatenate([own, other]), ddof=1)
        if pooled_std > 0:
            result["effect_size"] = _effect_size_label(index / pooled_std)

    # Control deviation analysis
    own_ctrl = jdf[jdf["is_own_country"] == True]["ctrl_deviation"].dropna().values
    other_ctrl = jdf[jdf["is_own_country"] == False]["ctrl_deviation"].dropna().values
    result["n_own_ctrl"] = len(own_ctrl)
    result["n_other_ctrl"] = len(other_ctrl)
    if len(own_ctrl) >= 1:
        result["mean_ctrl_dev_own"] = float(own_ctrl.mean())
    if len(other_ctrl) >= 1:
        result["mean_ctrl_dev_other"] = float(other_ctrl.mean())
    if len(own_ctrl) >= 1 and len(other_ctrl) >= 1:
        idx_ctrl = float(own_ctrl.mean() - other_ctrl.mean())
        result["home_bias_index_ctrl"] = idx_ctrl
        ci_lo_c, ci_hi_c = bootstrap_ci(own_ctrl, other_ctrl)
        result["ci_lo_ctrl"] = ci_lo_c
        result["ci_hi_ctrl"] = ci_hi_c
        if len(own_ctrl) >= 3 and len(other_ctrl) >= 3:
            result["p_value_ctrl"] = permutation_test(own_ctrl, other_ctrl)

    return result


def home_bias_all_judges(
    df: pd.DataFrame,
    competition_id: Optional[str] = None,
) -> pd.DataFrame:
    """Compute home bias stats for every judge and return a DataFrame."""
    results = []
    for judge_id in df["judge_id"].unique():
        results.append(home_bias_for_judge(judge_id, df, competition_id))
    return pd.DataFrame(results)


def country_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Mean deviation by judge_country (rows) x gymnast_country (cols)."""
    return df.pivot_table(
        index="judge_country",
        columns="gymnast_country",
        values="deviation",
        aggfunc="mean",
    )
