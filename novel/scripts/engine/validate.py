"""Validators for what the roles write into the workspace. Each returns a list of error strings."""
from __future__ import annotations

from pathlib import Path
from typing import Any, List, Tuple

from .common import ChapterPaths, load_json, non_ws_len, read_text
from .rubric import CC_SUBSTANCE, QJ_DIMENSIONS, score_of

DELTA_OPS = ("set", "inc", "add", "remove", "foreshadow")
STATE_TOP_LEVEL = ("characters", "items", "locations", "factions", "world_state", "active_foreshadowing")
FORESHADOW_VALUES = ("planted", "advanced", "resolved")
HINT_TYPES = ("world_rule", "ability", "known_fact", "relationship")
MIN_DRAFT_CHARS = 800


def _json(path: Path) -> Tuple[Any, List[str]]:
    if not path.exists():
        return None, [f"missing: {path.name}"]
    data = load_json(path)
    if not isinstance(data, dict):
        return None, [f"{path.name}: not a JSON object"]
    return data, []


def _score_errors(container: Any, keys, label: str) -> List[str]:
    if not isinstance(container, dict):
        return [f"{label}: expected object"]
    errs = []
    for key in keys:
        s = score_of(container.get(key))
        if s is None:
            errs.append(f"{label}.{key}: missing or non-numeric score")
        elif not 1 <= s <= 5:
            errs.append(f"{label}.{key}: {s} out of range [1, 5]")
    return errs


def draft(root: Path, chapter: int) -> List[str]:
    text = read_text(root / ChapterPaths(chapter).draft)
    if text is None:
        return ["missing: chapter draft"]
    n = non_ws_len(text)
    if n < MIN_DRAFT_CHARS:
        return [f"chapter draft too short ({n} chars, need >= {MIN_DRAFT_CHARS})"]
    return []


def style_refiner(root: Path, chapter: int) -> List[str]:
    cp = ChapterPaths(chapter)
    data, errs = _json(root / cp.sr_log)
    if errs:
        return errs
    if not isinstance(data.get("changes"), list):
        errs.append("changes_log: `changes` must be an array")
    return errs + draft(root, chapter)


def revision(root: Path, chapter: int) -> List[str]:
    cp = ChapterPaths(chapter)
    data, errs = _json(root / cp.revision_diff)
    if errs:
        return errs
    if not isinstance(data.get("modified_paragraphs"), list):
        errs.append("revision_diff: `modified_paragraphs` must be an array")
    return errs + draft(root, chapter)


def quality_judge(root: Path, chapter: int) -> List[str]:
    data, errs = _json(root / ChapterPaths(chapter).qj_raw)
    if errs:
        return errs
    cv = data.get("contract_verification")
    if not isinstance(cv, dict):
        errs.append("missing: contract_verification (object)")
    else:
        for key in ("l1_checks", "l2_checks", "l3_checks", "ls_checks", "platform_hard_gates"):
            if not isinstance(cv.get(key, []), list):
                errs.append(f"contract_verification.{key}: expected array")
    errs += _score_errors(data.get("scores"), QJ_DIMENSIONS, "scores")
    if not isinstance(data.get("required_fixes", []), list):
        errs.append("required_fixes: expected array")
    return errs


def content_critic(root: Path, chapter: int) -> List[str]:
    data, errs = _json(root / ChapterPaths(chapter).cc_raw)
    if errs:
        return errs
    errs += _score_errors(data.get("content_substance"), CC_SUBSTANCE, "content_substance")
    if "reader_evaluation" not in data:
        errs.append("missing: reader_evaluation (object or null)")
    elif data["reader_evaluation"] is not None:
        errs += _score_errors(data["reader_evaluation"], ("overall_engagement",), "reader_evaluation")
    for key in ("pov_boundary_issues", "logic_review", "substance_issues"):
        if not isinstance(data.get(key, []), list):
            errs.append(f"{key}: expected array")
    return errs


def delta_ops(delta: dict) -> Tuple[List[dict], List[str]]:
    """Split ops into (valid, problems). Invalid ops are dropped, not fatal (protocol §10.6)."""
    valid, problems = [], []
    for i, op in enumerate(delta.get("ops") or []):
        if not isinstance(op, dict) or op.get("op") not in DELTA_OPS or not isinstance(op.get("path"), str):
            problems.append(f"ops[{i}]: invalid op/path")
            continue
        if op["op"] == "foreshadow":
            if "." in op["path"] or op.get("value") not in FORESHADOW_VALUES:
                problems.append(f"ops[{i}]: foreshadow needs a single-level id and value in {FORESHADOW_VALUES}")
                continue
        else:
            parts = op["path"].split(".")
            if not 2 <= len(parts) <= 4 or parts[0] not in STATE_TOP_LEVEL or "value" not in op:
                problems.append(f"ops[{i}]: path must be 2-4 levels under {STATE_TOP_LEVEL} and carry a value")
                continue
        valid.append(op)
    return valid, problems


def summarizer(root: Path, chapter: int) -> List[str]:
    cp = ChapterPaths(chapter)
    errs: List[str] = []
    summary = read_text(root / cp.summary)
    if summary is None or non_ws_len(summary) < 50:
        errs.append("missing or empty: chapter summary")
    delta, derr = _json(root / cp.delta)
    if derr:
        return errs + derr
    if not isinstance(delta.get("chapter"), int):
        errs.append("delta: `chapter` must be int")
    sid = delta.get("storyline_id")
    if not isinstance(sid, str) or not sid:
        errs.append("delta: `storyline_id` must be a non-empty string")
    elif not (root / ChapterPaths.memory(sid)).exists():
        errs.append(f"missing: {ChapterPaths.memory(sid)}")
    if not isinstance(delta.get("ops"), list):
        errs.append("delta: `ops` must be an array")
    hints = delta.get("canon_hints")
    if not isinstance(hints, list):
        errs.append("delta: `canon_hints` must be an array (may be empty)")
    else:
        for i, h in enumerate(hints):
            if not isinstance(h, dict) or h.get("type") not in HINT_TYPES \
                    or h.get("confidence") not in ("high", "medium"):
                errs.append(f"delta: canon_hints[{i}] needs type in {HINT_TYPES} and confidence high|medium")
    return errs


def continuity_report(data: Any) -> List[str]:
    if not isinstance(data, dict):
        return ["report: not a JSON object"]
    errs = []
    for key in ("alignment_checks", "continuity_issues"):
        items = data.get(key)
        if not isinstance(items, list):
            errs.append(f"report: `{key}` must be an array")
            continue
        for i, issue in enumerate(items):
            if not isinstance(issue, dict) or issue.get("severity") not in ("high", "medium", "low"):
                errs.append(f"report: {key}[{i}] needs severity high|medium|low")
            elif issue.get("auto_fixable") and not all(
                    isinstance(issue.get(k), t) for k, t in
                    (("fix_chapter", int), ("current_text", str), ("suggested_fix", str))):
                errs.append(f"report: {key}[{i}] auto_fixable needs fix_chapter/current_text/suggested_fix")
    return errs
