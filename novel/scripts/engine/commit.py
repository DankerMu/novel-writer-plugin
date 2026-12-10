"""Commit: move one accepted chapter from staging/ into the project proper.

The only code path that writes chapters/, summaries/, evaluations/, state/ and
foreshadowing/. Everything is validated before the first write. Once writing
starts a marker is left in the lock directory, so an interrupted commit is
simply run again: state ops are applied at most once per chapter and every
other step is idempotent.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import maintenance, validate
from .common import (ChapterPaths, EngineError, LOCK_DIR, append_jsonl, load_json, non_ws_len,
                     now_iso, read_text, save_checkpoint, warn, write_json)

FORMAL_GLOBS = ("chapters/*.md", "summaries/*.md", "evaluations/*.json",
                "state/current-state.json", "foreshadowing/global.json", "storylines/*/memory.md",
                "world/rules.json", "characters/active/*.json", "volumes/*/outline.md",
                "volumes/*/chapter-contracts/*", "style-profile.json")
FORESHADOW_RANK = {"planted": 1, "advanced": 2, "resolved": 3}
SLIDING_PENDING = "logs/.sliding-window-pending.json"
EMPTY_STATE = {"schema_version": 1, "state_version": 0, "last_updated_chapter": 0,
               "characters": {}, "world_state": {}, "active_foreshadowing": []}


# --------------------------------------------------------------------------- tamper guard

def snapshot(root: Path) -> Dict[str, str]:
    """Hash every committed file. Taken when a chapter starts, compared at commit."""
    snap: Dict[str, str] = {}
    for pattern in FORMAL_GLOBS:
        for p in sorted(root.glob(pattern)):
            if p.is_file():
                snap[p.relative_to(root).as_posix()] = hashlib.sha1(p.read_bytes()).hexdigest()
    return snap


def tampered(root: Path) -> List[str]:
    """Committed files changed since the chapter started (i.e. written outside staging/)."""
    before = load_json(root / LOCK_DIR / "snapshot.json")
    if not isinstance(before, dict):
        return []
    now = snapshot(root)
    changed = [f"modified: {p}" for p in before if p in now and now[p] != before[p]]
    changed += [f"deleted: {p}" for p in before if p not in now]
    changed += [f"added: {p}" for p in now if p not in before]
    return sorted(changed)


# --------------------------------------------------------------------------- state ops

def _walk(state: dict, parts: List[str]) -> dict:
    node = state
    for key in parts:
        nxt = node.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            node[key] = nxt
        node = nxt
    return node


def apply_ops(state: dict, ops: List[dict]) -> int:
    """Apply set / inc / add / remove ops in order; returns how many were applied."""
    applied = 0
    for op in ops:
        kind = op["op"]
        if kind == "foreshadow":
            continue  # handled by merge_foreshadowing
        parts = op["path"].split(".")
        parent, leaf, value = _walk(state, parts[:-1]), parts[-1], op.get("value")
        if kind == "set":
            parent[leaf] = value
        elif kind == "inc":
            current = parent.get(leaf, 0)
            if not isinstance(current, (int, float)) or isinstance(current, bool) \
                    or not isinstance(value, (int, float)) or isinstance(value, bool):
                warn(f"inc 跳过（非数值）: {op['path']}")
                continue
            parent[leaf] = current + value
        elif kind == "add":
            current = parent.get(leaf)
            if current is None:
                parent[leaf] = [value]
            elif isinstance(current, list):
                if value not in current:
                    current.append(value)
            else:
                parent[leaf] = [current, value]
        elif kind == "remove":
            current = parent.get(leaf)
            if isinstance(current, list) and "value" in op and value is not None:
                parent[leaf] = [v for v in current if v != value]
            else:
                parent.pop(leaf, None)
        applied += 1
    return applied


def merge_foreshadowing(root: Path, volume: int, chapter: int, storyline_id: str, ops: List[dict]) -> int:
    fs_ops = [op for op in ops if op["op"] == "foreshadow"]
    if not fs_ops:
        return 0
    path = root / "foreshadowing/global.json"
    data = load_json(path, default={"foreshadowing": []})
    if not isinstance(data, dict) or not isinstance(data.get("foreshadowing"), list):
        data = {"foreshadowing": []}
    by_id = {i["id"]: i for i in data["foreshadowing"] if isinstance(i, dict) and "id" in i}
    plan = load_json(root / f"volumes/vol-{volume:02d}/foreshadowing.json", default={})
    plan_by_id = {i["id"]: i for i in (plan.get("foreshadowing") or [])
                  if isinstance(i, dict) and "id" in i} if isinstance(plan, dict) else {}
    for op in fs_ops:
        fid, action = op["path"], op["value"]
        item = by_id.get(fid)
        if item is None:
            item = {"id": fid, "status": action, "history": []}
            data["foreshadowing"].append(item)
            by_id[fid] = item
        planned = plan_by_id.get(fid, {})
        for key, fallback in (("description", fid), ("scope", "medium"), ("target_resolve_range", None)):
            if item.get(key) is None:  # facts already recorded are never overwritten by the plan
                item[key] = planned.get(key) if planned.get(key) is not None else fallback
        history = item.setdefault("history", [])
        if not any(h.get("chapter") == chapter and h.get("action") == action for h in history):
            history.append({"chapter": chapter, "action": action, "detail": op.get("detail", "")})
        if FORESHADOW_RANK[action] > FORESHADOW_RANK.get(item.get("status"), 0):
            item["status"] = action
        if action == "planted" and item.get("planted_chapter") is None:
            item["planted_chapter"] = chapter
        if not item.get("planted_storyline"):
            item["planted_storyline"] = storyline_id
        item["last_updated_chapter"] = max(chapter, item.get("last_updated_chapter") or 0)
    write_json(path, data)
    return len(fs_ops)


def unrecorded_plantings(root: Path, volume: int, chapter: int) -> List[str]:
    """Foreshadowing the volume plan says is planted in this chapter, yet absent from the tracker."""
    plan = load_json(root / f"volumes/vol-{volume:02d}/foreshadowing.json", default={})
    tracked = load_json(root / "foreshadowing/global.json", default={})
    known = {i.get("id") for i in (tracked.get("foreshadowing") or []) if isinstance(i, dict)} \
        if isinstance(tracked, dict) else set()
    items = (plan.get("foreshadowing") or []) if isinstance(plan, dict) else []
    return sorted(i["id"] for i in items
                  if isinstance(i, dict) and i.get("id") and i.get("planted_chapter") == chapter
                  and i["id"] not in known)


def upgrade_canon(root: Path, chapter: int, hints: List[dict]) -> List[str]:
    """planned -> established for exactly the ids named with high confidence."""
    upgraded: List[str] = []
    targets = {h["target_id"] for h in hints
               if isinstance(h, dict) and h.get("confidence") == "high" and isinstance(h.get("target_id"), str)}
    if not targets:
        return upgraded
    rules_path = root / "world/rules.json"
    rules_doc = load_json(rules_path)
    rules = rules_doc if isinstance(rules_doc, list) else (rules_doc or {}).get("rules", [])
    dirty = False
    for r in rules:
        if isinstance(r, dict) and r.get("id") in targets and r.get("canon_status") == "planned":
            r["canon_status"], r["last_verified"] = "established", chapter
            if r.get("introduced_chapter") is None:
                r["introduced_chapter"] = chapter
            upgraded.append(r["id"])
            dirty = True
    if dirty:
        write_json(rules_path, rules_doc)
    by_slug: Dict[str, List[tuple]] = {}
    for t in targets:
        parts = t.split("/", 2)
        if len(parts) == 3:
            by_slug.setdefault(parts[0], []).append((parts[1], parts[2], t))
    label_key = {"abilities": "name", "known_facts": "fact", "relationships": "target"}
    for slug, wanted in by_slug.items():
        cpath = root / f"characters/active/{slug}.json"
        cdata = load_json(cpath)
        if not isinstance(cdata, dict):
            continue
        dirty = False
        for arr_key, label, target_id in wanted:
            for item in cdata.get(arr_key) or []:
                if isinstance(item, dict) and item.get(label_key.get(arr_key, "")) == label \
                        and item.get("canon_status") == "planned":
                    item["canon_status"], item["last_verified"] = "established", chapter
                    upgraded.append(target_id)
                    dirty = True
        if dirty:
            write_json(cpath, cdata)
    for target in upgraded:
        append_jsonl(root / "state/changelog.jsonl",
                     {"chapter": chapter, "op": "canon_upgrade", "target": target,
                      "from": "planned", "to": "established"})
    return upgraded


# --------------------------------------------------------------------------- commit

def _move(root: Path, src: str, dst: str) -> None:
    s, d = root / src, root / dst
    if s.exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(d))
    elif not d.exists():
        raise EngineError(f"提交失败：{src} 与 {dst} 都不存在")


def sliding_window_due(last_completed: int) -> bool:
    return last_completed >= 10 and last_completed % 5 == 0


def in_progress(root: Path) -> bool:
    return (root / LOCK_DIR / "committing").exists()


def commit(root: Path, checkpoint: dict, meta: dict, gate_record: dict) -> dict:
    """Validate, then promote staging -> project. Returns the chapter result."""
    chapter, volume = meta["chapter"], meta["volume"]
    cp = ChapterPaths(chapter)

    if not in_progress(root):
        errors = validate.draft(root, chapter) + validate.summarizer(root, chapter)
        if errors:
            raise EngineError("提交前校验失败: " + "; ".join(errors))
        changed = tampered(root)
        if changed:
            raise EngineError(
                "本章处理期间，正式目录被直接改动（绕过了 staging/）: " + "; ".join(changed[:10]),
                "确认这些改动是你想要的，运行 `novel.py resolve accept-changes`；否则先恢复这些文件。")
        if (root / SLIDING_PENDING).exists():
            raise EngineError("滑窗一致性校验尚未完成，不能提交新章节。",
                              "运行 `novel.py next` 按提示完成校验，再运行 `novel.py window-done`。")
        (root / LOCK_DIR).mkdir(exist_ok=True)
        (root / LOCK_DIR / "committing").write_text(now_iso(), encoding="utf-8")

    delta = load_json(root / cp.delta, required=True)
    storyline_id = delta["storyline_id"]
    ops, problems = validate.delta_ops(delta)
    qj_raw = load_json(root / cp.qj_raw)

    # Applied at most once per chapter: these are the steps that are not idempotent.
    state_path = root / "state/current-state.json"
    state = load_json(state_path, default=None)
    if not isinstance(state, dict):
        state = dict(EMPTY_STATE)
    if state.get("last_updated_chapter") != chapter:
        for p in problems:
            warn(f"第 {chapter} 章 {p}（已丢弃）")
        for u in delta.get("unknown_entities") or []:
            if isinstance(u, dict):
                append_jsonl(root / "logs/unknown-entities.jsonl", dict(u, chapter=chapter))
        for s_ in ((qj_raw or {}).get("anti_ai") or {}).get("blacklist_update_suggestions") or []:
            if isinstance(s_, dict) and s_.get("phrase"):
                append_jsonl(root / "logs/blacklist-suggestions.jsonl", dict(s_, chapter=chapter))
        applied = apply_ops(state, ops)
        state["state_version"] = int(state.get("state_version", 0)) + 1
        state["last_updated_chapter"] = chapter
        append_jsonl(root / "state/changelog.jsonl",
                     {"chapter": chapter, "state_version": state["state_version"],
                      "ops_applied": applied, "ops_dropped": len(problems), "ops": ops})
        write_json(state_path, state)

    # Idempotent from here on.
    merge_foreshadowing(root, volume, chapter, storyline_id, ops)
    # A rule the chapter contract set out to introduce is canon once the chapter is in, whether or
    # not the summarizer thought to say so: later chapters must be told about what readers have seen.
    introduced = [{"target_id": rid, "confidence": "high"} for rid in meta.get("introducing_rules") or []]
    upgraded = upgrade_canon(root, chapter, list(delta.get("canon_hints") or []) + introduced)
    unplanted = unrecorded_plantings(root, volume, chapter)
    unknown = [u for u in delta.get("unknown_entities") or [] if isinstance(u, dict)]

    # evaluation record
    text = read_text(root / cp.draft) or read_text(root / cp.final_chapter) or ""
    eval_doc = {
        "chapter": chapter,
        "eval_used": qj_raw,
        "content_eval": load_json(root / cp.cc_raw),
        "metadata": {"gate": gate_record, "committed_at": now_iso()},
    }
    if eval_doc["eval_used"] is not None or not (root / cp.final_eval).exists():
        write_json(root / cp.final_eval, eval_doc)

    _move(root, cp.draft, cp.final_chapter)
    _move(root, cp.summary, cp.final_summary)
    _move(root, ChapterPaths.memory(storyline_id), ChapterPaths.memory(storyline_id, staging=False))

    lock_info = load_json(root / LOCK_DIR / "info.json", default={})
    result = {
        "chapter": chapter,
        "storyline_id": storyline_id,
        "word_count": non_ws_len(text),
        "overall": gate_record.get("overall"),
        "overall_engagement": gate_record.get("overall_engagement"),
        "content_substance_overall": gate_record.get("content_substance_overall"),
        "gate_decision": gate_record.get("decision"),
        "revisions": checkpoint.get("revision_count", 0),
        "force_passed": bool(gate_record.get("force_passed")),
        "canon_upgraded": upgraded,
        "foreshadowing_not_planted": unplanted,
    }
    write_json(root / cp.log, dict(result, started_at=lock_info.get("started"), committed_at=now_iso(),
                                   risk_flags=gate_record.get("risk_flags", [])))

    # checkpoint + follow-ups
    checkpoint.update({
        "last_completed_chapter": chapter, "pipeline_stage": "committed", "inflight_chapter": None,
        "revision_count": 0, "revision_scope": None, "failed_dimensions": [], "failed_tracks": [],
        "attempts": {}, "post_gate": None, "force_passed": False, "lint_waived": False,
    })
    trial = checkpoint.pop("resume_state", None) == "QUICK_START"
    last_planned = chapter >= meta["chapter_end"]
    notices: List[dict] = []
    if unplanted:
        notices.append({"type": "foreshadowing_not_planted", "ids": unplanted,
                        "message": "规划在本章埋设的伏笔没有被记录为已埋设: " + "、".join(unplanted)
                                   + "。正文可能没写到，也可能写了但没记上；后续章节推进它之前需要确认。"})
    if trial:
        checkpoint["orchestrator_state"] = "QUICK_START"
        if last_planned:
            notices.append({"type": "trial_done", "message": "黄金三章已写完，回到开书流程看结果、定去向。",
                            "reference": "references/start/quick-start-workflow.md"})
    elif last_planned:
        checkpoint["orchestrator_state"] = "VOL_REVIEW"
        notices.append({"type": "volume_end", "message": f"第 {volume} 卷已写完，进入卷末回顾。",
                        "reference": "references/start/vol-review.md"})
    else:
        checkpoint["orchestrator_state"] = "WRITING"
    if sliding_window_due(chapter):
        start = max(1, chapter - 9)
        write_json(root / SLIDING_PENDING, {"chapter": chapter, "volume": volume,
                                            "window": [start, chapter], "created_at": now_iso()})
        notices.append({"type": "sliding_window", "blocking": True,
                        "message": f"第 {start}–{chapter} 章滑窗一致性校验到期，完成前不能写下一章。"})
    if chapter % 5 == 0:
        notices.append({"type": "quality_brief", "data": quality_brief(root, chapter)})
    if chapter >= 10 and chapter % 10 == 0:
        notices.append({"type": "foreshadow_and_storyline_review",
                        "reference": "references/start/quality-review.md"})
    total_unknown = sum(1 for _ in open(root / "logs/unknown-entities.jsonl", encoding="utf-8")) \
        if (root / "logs/unknown-entities.jsonl").exists() else 0
    if unknown and total_unknown >= 3:
        notices.append({"type": "unknown_entities", "count": total_unknown,
                        "message": "正文中出现未建档的命名实体，见 logs/unknown-entities.jsonl。"})
    drift = maintenance.style_drift_check(root, chapter)  # after the move: measures committed chapters
    if drift:
        notices.append(drift)
    result["notices"] = notices
    save_checkpoint(root, checkpoint)  # the commit is final from here; the rest is tidying up
    cleanup_staging(root, chapter)
    shutil.rmtree(root / LOCK_DIR, ignore_errors=True)
    return result


def cleanup_staging(root: Path, chapter: int) -> None:
    c = f"chapter-{chapter:03d}"
    for sub in ("chapters", "summaries", "evaluations", "state", "logs", "lint", "manifests"):
        d = root / "staging" / sub
        if d.is_dir():
            for p in d.glob(f"*{c}*"):
                p.unlink()
    shutil.rmtree(root / "staging/context", ignore_errors=True)


def quality_brief(root: Path, chapter: int, span: int = 5) -> dict:
    scores = {}
    for c in range(max(1, chapter - span + 1), chapter + 1):
        doc = load_json(root / ChapterPaths(c).final_eval, default={})
        overall = ((doc.get("metadata") or {}).get("gate") or {}).get("overall") if isinstance(doc, dict) else None
        if isinstance(overall, (int, float)):
            scores[c] = overall
    avg: Optional[float] = round(sum(scores.values()) / len(scores), 2) if scores else None
    return {"chapters": sorted(scores), "average_overall": avg,
            "low_chapters": [c for c, s in sorted(scores.items()) if s < 3.5]}
