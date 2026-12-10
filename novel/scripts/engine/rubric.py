"""The scoring rubric — the single source the roles, validators and gate agree on.

QualityJudge scores five dimensions; everything else it checks is a pass/fail
compliance fact. ContentCritic scores three substance dimensions plus one overall
reader-engagement number. `overall` is always recomputed here, never trusted from
a model's arithmetic.
"""
from __future__ import annotations

from typing import Dict, Optional

# QualityJudge Track 2 (weights sum to 1.0)
QJ_DIMENSIONS: Dict[str, float] = {
    "plot_logic": 0.26,
    "character": 0.26,
    "pacing": 0.13,
    "style_naturalness": 0.19,
    "tonal_variance": 0.16,
}

# ContentCritic Track 4 (weights sum to 1.0)
CC_SUBSTANCE: Dict[str, float] = {
    "information_density": 0.40,
    "plot_progression": 0.35,
    "dialogue_efficiency": 0.25,
}

THRESHOLDS = {"pass": 4.0, "polish": 3.5, "revise": 3.0, "pause_for_user": 2.0}
DIMENSION_FAIL_BELOW = 3.5      # a dimension below this lands in failed_dimensions
TONAL_VARIANCE_HARD_GATE = 3.0  # below this → revise regardless of overall
SUBSTANCE_FAIL_BELOW = 3.0
SUBSTANCE_SEVERE_BELOW = 2.0
GOLDEN_ENGAGEMENT_FLOOR = 3.0   # chapters 1-3 with a platform guide
ENGAGEMENT_POLISH_BELOW = 2.5
ENGAGEMENT_WARN_BELOW = 3.0


def score_of(entry) -> Optional[float]:
    """A dimension entry is either a number or {"score": number, ...}."""
    if isinstance(entry, bool):
        return None
    if isinstance(entry, (int, float)):
        return float(entry)
    if isinstance(entry, dict) and isinstance(entry.get("score"), (int, float)) \
            and not isinstance(entry.get("score"), bool):
        return float(entry["score"])
    return None


def weighted(scores: dict, weights: Dict[str, float]) -> Optional[float]:
    total = 0.0
    for dim, w in weights.items():
        s = score_of(scores.get(dim)) if isinstance(scores, dict) else None
        if s is None:
            return None
        total += s * w
    return round(total, 2)


def qj_overall(qj_eval: dict) -> Optional[float]:
    return weighted(qj_eval.get("scores") or {}, QJ_DIMENSIONS)


def cc_substance_overall(cc_eval: dict) -> Optional[float]:
    return weighted(cc_eval.get("content_substance") or {}, CC_SUBSTANCE)
