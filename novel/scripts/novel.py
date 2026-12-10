#!/usr/bin/env python3
"""novel.py — command-line engine for the novel skill (Python 3.8+, stdlib only).

Every command prints one JSON object on stdout. The host agent reads `action`
and `say`, does what the action asks, and calls the command named in `then`.

  init         create a new novel project from the bundled templates
  next         advance the chapter pipeline to the next thing a model must do
  resolve      record a user decision (accept | rewrite | reevaluate | retry | waive-lint | accept-changes)
  window-done  finish a sliding-window consistency check
  status       project dashboard data
  state        set the orchestrator state (used by the start / planning flows)
  role-task    prepare a setup / planning task (world-builder, plot-architect) and its dispatch prompt
  plan-check   check the volume plan a plot-architect left in staging/
  plan-commit  adopt the checked plan into volumes/
  volume-report  numbers for the end-of-volume review
  reset-trial  throw away the trial chapters and their plan, keep the setup
  info         where the skill's files live
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import commit as commit_mod  # noqa: E402
from engine import pipeline, planning  # noqa: E402
from engine.common import (CHECKPOINT, EngineError, NOVEL_PY, REFS_DIR, ROLES_DIR, SKILL_ROOT,  # noqa: E402
                           TEMPLATES_DIR, ChapterPaths, load_checkpoint, load_json, non_ws_len,
                           now_iso, read_text, save_checkpoint, write_json, write_text)

STATES = ("QUICK_START", "VOL_PLANNING", "WRITING", "CHAPTER_REWRITE", "VOL_REVIEW")
PROJECT_DIRS = ("chapters", "summaries", "evaluations", "logs", "state", "foreshadowing", "storylines",
                "characters/active", "world", "volumes",
                "staging/chapters", "staging/summaries", "staging/state", "staging/storylines",
                "staging/evaluations", "staging/logs", "staging/lint", "staging/manifests")


def cmd_init(args) -> dict:
    root = Path(args.project).resolve()
    if (root / CHECKPOINT).exists():
        raise EngineError(f"{root} 已经是小说项目。", "用 `novel.py status` 查看进度。")
    for d in PROJECT_DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    brief = read_text(TEMPLATES_DIR / "brief-template.md", required=True)
    write_text(root / "brief.md", brief)
    profile = load_json(TEMPLATES_DIR / "style-profile-template.json", required=True)
    profile["platform"] = args.platform
    if args.voice == "custom":      # the voice comes from the author's own samples, no preset fills the gaps
        profile["voice_persona"] = dict(profile.get("voice_persona") or {}, voice_lock=True)
    elif args.voice:
        preset = load_json(TEMPLATES_DIR / "voice-personas" / f"{args.voice}.json", required=True)
        profile["voice_persona"] = dict(preset["voice_persona"], voice_lock=False)
    write_json(root / "style-profile.json", profile)
    shutil.copyfile(TEMPLATES_DIR / "ai-blacklist.json", root / "ai-blacklist.json")
    write_json(root / "state/current-state.json", dict(commit_mod.EMPTY_STATE))
    write_json(root / "foreshadowing/global.json", {"foreshadowing": []})
    write_json(root / "storylines/storyline-spec.json", {"spec_version": 1, "rules": []})
    write_json(root / "storylines/storylines.json", {
        "storylines": [], "relationships": [],
        "storyline_types": ["type:main_arc", "type:faction_conflict", "type:conspiracy",
                            "type:mystery", "type:character_arc", "type:parallel_timeline"]})
    cp = {"last_completed_chapter": 0, "current_volume": 0, "orchestrator_state": "QUICK_START",
          "pipeline_stage": None, "inflight_chapter": None, "revision_count": 0}
    save_checkpoint(root, cp)
    return {"action": "initialized", "project": root.as_posix(),
            "say": "项目骨架已创建。接下来填写 brief.md，再按开书流程构建世界观、角色和风格。",
            "files": ["brief.md", "style-profile.json", "ai-blacklist.json", CHECKPOINT],
            "reference": (REFS_DIR / "start" / "quick-start-workflow.md").as_posix()}


def cmd_state(args) -> dict:
    root = Path(args.project).resolve()
    cp = load_checkpoint(root)
    if cp.get("inflight_chapter") is not None:
        raise EngineError("有章节正在处理中，不能改状态。", "先完成或 `novel.py resolve rewrite` 当前章节。")
    cp["orchestrator_state"] = args.set
    if args.volume is not None:
        cp["current_volume"] = args.volume
    save_checkpoint(root, cp)
    return {"action": "state_set", "state": cp["orchestrator_state"],
            "current_volume": cp.get("current_volume"), "say": f"状态已更新为 {args.set}。"}


def cmd_role_task(args) -> dict:
    extras = {}
    for pair in args.set or []:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise EngineError(f"--set 需要 key=value 形式: {pair}")
        extras[key] = value
    return planning.role_task(Path(args.project).resolve(), args.role, args.mode,
                              request=args.request, inputs=args.input, extras=extras)


def cmd_status(args) -> dict:
    root = Path(args.project).resolve()
    cp = load_checkpoint(root)
    last = int(cp.get("last_completed_chapter", 0))
    scores, words, engagement, revised, forced, decisions = {}, 0, {}, 0, 0, {}
    for c in range(1, last + 1):
        p = ChapterPaths(c)
        text = read_text(root / p.final_chapter)
        words += non_ws_len(text) if text else 0
        doc = load_json(root / p.final_eval, default={})
        g = ((doc.get("metadata") or {}).get("gate") or {}) if isinstance(doc, dict) else {}
        if isinstance(g.get("overall"), (int, float)):
            scores[c] = g["overall"]
        if isinstance(g.get("overall_engagement"), (int, float)):
            engagement[c] = g["overall_engagement"]
        if g.get("decision"):
            decisions[g["decision"]] = decisions.get(g["decision"], 0) + 1
        revised += 1 if g.get("revisions") else 0
        forced += 1 if g.get("force_passed") else 0

    def avg(d, keys=None):
        vals = [d[k] for k in (keys or d) if k in d]
        return round(sum(vals) / len(vals), 2) if vals else None

    recent = [c for c in range(max(1, last - 9), last + 1)]
    fs = load_json(root / "foreshadowing/global.json", default={})
    items = [i for i in (fs.get("foreshadowing") or []) if isinstance(i, dict)] if isinstance(fs, dict) else []
    overdue = [i["id"] for i in items if i.get("status") != "resolved" and i.get("scope") == "short"
               and isinstance(i.get("target_resolve_range"), list) and len(i["target_resolve_range"]) == 2
               and last > i["target_resolve_range"][1]]
    drift = load_json(root / "style-drift.json", default={})
    unknown = root / "logs/unknown-entities.jsonl"
    suggestions = root / "logs/blacklist-suggestions.jsonl"

    def lines(path):
        return sum(1 for _ in open(path, encoding="utf-8")) if path.exists() else 0

    brief = read_text(root / "brief.md") or ""
    named = re.search(r"^- \*\*书名\*\*[:：][ \t]*([^\n<]*)", brief, re.M)
    title = named.group(1).strip() if named else None
    if not title or title.startswith("{"):      # still the template placeholder
        title = None
    return {
        "action": "status", "project": root.as_posix(), "title": title,
        "state": cp.get("orchestrator_state"), "current_volume": cp.get("current_volume"),
        "quick_start_next": planning.quick_start_next(root, cp),
        "last_completed_chapter": last, "total_chars": words,
        "in_flight": {"chapter": cp.get("inflight_chapter"), "stage": cp.get("pipeline_stage"),
                      "revision_count": cp.get("revision_count", 0)}
        if cp.get("inflight_chapter") is not None else None,
        "sliding_window_pending": load_json(root / commit_mod.SLIDING_PENDING),
        "quality": {"average_overall": avg(scores), "recent10_average": avg(scores, recent),
                    "best": max(scores.items(), key=lambda kv: kv[1], default=None),
                    "worst": min(scores.items(), key=lambda kv: kv[1], default=None),
                    "low_chapters": [c for c, s in sorted(scores.items()) if s < 3.5],
                    "average_engagement": avg(engagement), "gate_decisions": decisions,
                    "revised_chapters": revised, "force_passed_chapters": forced},
        "foreshadowing": {"active": sum(1 for i in items if i.get("status") != "resolved"),
                          "resolved": sum(1 for i in items if i.get("status") == "resolved"),
                          "overdue_short": overdue},
        "style_drift_active": bool(isinstance(drift, dict) and drift.get("active")),
        "unknown_entities": lines(unknown),
        "blacklist_suggestions": lines(suggestions),
        "generated_at": now_iso(),
    }


def cmd_info(args) -> dict:
    return {"action": "info", "skill_root": SKILL_ROOT.as_posix(), "engine": NOVEL_PY.as_posix(),
            "roles": {p.stem: p.as_posix() for p in sorted(ROLES_DIR.glob("*.md"))},
            "references": REFS_DIR.as_posix(), "templates": TEMPLATES_DIR.as_posix(),
            "python": sys.version.split()[0]}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="novel.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command")
    sub.required = True
    voices = sorted(p.stem for p in (TEMPLATES_DIR / "voice-personas").glob("*.json"))
    root_of = lambda a: Path(a.project).resolve()  # noqa: E731

    def add(name, func, project=True):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        if project:
            p.add_argument("--project", "-p", default=".", help="novel project root (default: cwd)")
        return p

    p = add("init", cmd_init)
    p.add_argument("--platform", default="general",
                   help="fanqie | qidian | jinjiang | general (default) | any custom label")
    p.add_argument("--voice", choices=voices + ["custom"],
                   help="narrator voice preset, or `custom` to take the voice from the author's samples only")
    p = add("next", lambda a: pipeline.step(Path(a.project).resolve(), begin_new=a.begin))
    p.add_argument("--begin", action="store_true", help="start the next chapter if none is in flight")
    p = add("resolve", lambda a: pipeline.resolve(Path(a.project).resolve(), a.choice))
    p.add_argument("choice", choices=["accept", "rewrite", "reevaluate", "retry", "waive-lint", "accept-changes"])
    add("window-done", lambda a: pipeline.window_done(Path(a.project).resolve()))
    add("status", cmd_status)
    p = add("state", cmd_state)
    p.add_argument("--set", required=True, choices=STATES)
    p.add_argument("--volume", type=int)
    p = add("role-task", cmd_role_task)
    p.add_argument("role", choices=sorted(planning.ROLE_MODES))
    p.add_argument("--mode", required=True, help="what the role should do; an unknown mode lists the valid ones")
    p.add_argument("--request", help="what the user asked for, in their words")
    p.add_argument("--input", action="append", help="a file the role should read (repeatable)")
    p.add_argument("--set", action="append", metavar="KEY=VALUE", help="extra manifest field (repeatable)")
    add("plan-check", lambda a: planning.plan_check_action(root_of(a)))
    add("plan-commit", lambda a: planning.plan_commit(root_of(a)))
    add("volume-report", lambda a: planning.volume_report(root_of(a)))
    add("reset-trial", lambda a: planning.reset_trial(root_of(a)))
    add("info", cmd_info, project=False)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        out = args.func(args)
        code = 0
    except EngineError as e:
        out = {"action": "blocked", "say": e.message, "hint": e.hint}
        code = 2
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
