"""Scoring helpers: rank computation and panel-level utilities."""
from __future__ import annotations

from typing import List, Tuple

import numpy as np
import pandas as pd


def rank_scores(scores: List[float]) -> List[int]:
    """Rank a list of E scores. Rank 1 = highest. Ties get the same (min) rank."""
    arr = np.array(scores, dtype=float)
    # numpy argsort descending → rank 1 is highest
    order = np.argsort(-arr, kind="stable")
    ranks = np.empty_like(order)
    ranks[order] = np.arange(1, len(arr) + 1)
    # Handle ties: assign minimum rank
    for val in np.unique(arr):
        mask = arr == val
        ranks[mask] = ranks[mask].min()
    return ranks.tolist()


def dropped_per_side(n: int = 6) -> int:
    """How many scores are dropped at each end of the panel: 1 for a panel of 6 or fewer, 2 for larger panels."""
    return 1 if n <= 6 else 2


def rank_label(rank: int, n: int = 6) -> str:
    """Return human-readable rank label."""
    if rank == 1:
        return "highest"
    if rank == n:
        return "lowest"
    if dropped_per_side(n) == 2 and rank in (2, n - 1):
        return f"rank {rank} (dropped zone)"
    return f"rank {rank}"


def dropped_mask(ranks: List[int], n: int = 6) -> List[bool]:
    """True if this rank is dropped under the official rule.

    Panel of 6: the highest and the lowest score are dropped and the middle four count.
    """
    k = dropped_per_side(n)
    return [r <= k or r > n - k for r in ranks]


def panel_summary(scores_df: pd.DataFrame) -> dict:
    """Given a DataFrame of E-scores for a single performance, return summary stats."""
    vals = scores_df["e_score"].values
    return {
        "min": float(np.min(vals)),
        "max": float(np.max(vals)),
        "range": float(np.max(vals) - np.min(vals)),
        "std": float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0,
        "mean": float(np.mean(vals)),
    }
