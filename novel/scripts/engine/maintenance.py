"""Periodic, fully deterministic upkeep that runs at commit time."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .common import (STYLE_DRIFT, STYLE_PROFILE, STYLE_SAMPLES, ChapterPaths, load_json, now_iso, run_tool,
                     write_json)

DRIFT_EVERY = 5
DRIFT_TRIGGER = 0.20      # relative deviation of mean sentence length that counts as drift
DRIFT_RECOVERED = 0.10
DRIFT_STALE_AFTER = 15    # chapters a correction may stay active without recovery
MIN_BASELINE_SENTENCES = 20
DRIFT_FILE = STYLE_DRIFT


def _sentence_mean(root: Path, relpaths) -> Optional[float]:
    total = count = 0
    for relp in relpaths:
        stats, err = run_tool("style_stats", [relp], root)
        if err is None and stats.get("sentences"):
            total += stats["sentence_length_mean"] * stats["sentences"]
            count += stats["sentences"]
    return total / count if count else None


def baseline_sentence_length(root: Path) -> Optional[float]:
    """Measured from the style samples with the same ruler used on the chapters;
    falls back to the number recorded in the style profile."""
    if (root / STYLE_SAMPLES).exists():
        stats, err = run_tool("style_stats", [STYLE_SAMPLES], root)
        if err is None and stats.get("sentences", 0) >= MIN_BASELINE_SENTENCES:
            return float(stats["sentence_length_mean"])
    profile = load_json(root / STYLE_PROFILE, default={})
    value = profile.get("avg_sentence_length") if isinstance(profile, dict) else None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def style_drift_check(root: Path, chapter: int) -> Optional[dict]:
    """Every 5 chapters compare recent sentence length with the baseline and
    switch the correction directive on or off. Returns a notice, or None."""
    if chapter % DRIFT_EVERY:
        return None
    window = [chapter - DRIFT_EVERY + 1, chapter]
    recent = [ChapterPaths(c).final_chapter for c in range(window[0], chapter + 1)]
    current = _sentence_mean(root, [p for p in recent if (root / p).exists()])
    baseline = baseline_sentence_length(root)
    if current is None or baseline is None:
        return None
    deviation = abs(current - baseline) / baseline
    existing = load_json(root / DRIFT_FILE)
    active = isinstance(existing, dict) and bool(existing.get("active"))
    info = {"type": "style_drift", "window": window, "baseline": round(baseline, 1),
            "current": round(current, 1), "deviation": round(deviation, 2)}

    def clear(reason: str) -> dict:
        existing.update({"active": False, "cleared_at": now_iso(), "cleared_reason": reason})
        write_json(root / DRIFT_FILE, existing)
        return dict(info, status="cleared", reason=reason, message="风格漂移纠偏已解除。")

    if active and deviation < DRIFT_RECOVERED:
        return clear("metrics_recovered")
    if active and chapter - int(existing.get("detected_chapter", chapter)) > DRIFT_STALE_AFTER:
        return clear("stale_timeout")  # the hint has had its chance; stop repeating it
    if deviation <= DRIFT_TRIGGER:
        return None
    longer = current > baseline
    directive = ("近几章句子偏长：多用短句和动作推进，把长句拆开" if longer
                 else "近几章句子偏短偏碎：允许适度的长句，让节奏有起伏")
    write_json(root / DRIFT_FILE, {
        "active": True,
        "detected_chapter": existing.get("detected_chapter", chapter) if active else chapter,
        "window": window,
        "drifts": [{"metric": "avg_sentence_length", "baseline": info["baseline"],
                    "current": info["current"], "directive": directive}],
        "created_at": now_iso(), "cleared_at": None, "cleared_reason": None})
    return dict(info, status="drifting",
                message=f"风格漂移：平均句长 {info['current']}（基线 {info['baseline']}），后续章节会带上纠偏提示。")
