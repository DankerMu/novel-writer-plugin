"""Shared helpers: paths, JSON I/O, checkpoint, tool runner."""
from __future__ import annotations

import datetime as _dt
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional, Tuple

SKILL_ROOT = Path(__file__).resolve().parents[2]
ROLES_DIR = SKILL_ROOT / "roles"
REFS_DIR = SKILL_ROOT / "references"
TEMPLATES_DIR = SKILL_ROOT / "templates"
TOOLS_DIR = SKILL_ROOT / "scripts" / "tools"
NOVEL_PY = SKILL_ROOT / "scripts" / "novel.py"

CHECKPOINT = ".checkpoint.json"
LOCK_DIR = ".novel.lock"
SCHEMA_VERSION = 3


class EngineError(Exception):
    """A condition the user (or orchestrator) must fix before the pipeline can go on."""

    def __init__(self, message: str, hint: str = ""):
        super().__init__(message)
        self.message = message
        self.hint = hint


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def warn(msg: str) -> None:
    print(f"[novel] WARN: {msg}", file=sys.stderr)


def load_json(path: Path, *, required: bool = False, default: Any = None) -> Any:
    if not path.exists():
        if required:
            raise EngineError(f"必需文件不存在: {path}")
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        if required:
            raise EngineError(f"JSON 解析失败: {path}: {e}")
        warn(f"JSON 解析失败，按缺失处理: {path}: {e}")
        return default


def read_text(path: Path, *, required: bool = False) -> Optional[str]:
    if not path.exists():
        if required:
            raise EngineError(f"必需文件不存在: {path}")
        return None
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_json(path: Path, data: Any) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def non_ws_len(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


# --------------------------------------------------------------------------- paths

class ChapterPaths:
    """All per-chapter file locations, relative to the project root."""

    def __init__(self, chapter: int):
        c = f"{chapter:03d}"
        self.chapter = chapter
        self.draft = f"staging/chapters/chapter-{c}.md"
        self.sr_log = f"staging/logs/style-refiner-chapter-{c}-changes.json"
        self.revision_diff = f"staging/logs/revision-diff-chapter-{c}.json"
        self.qj_raw = f"staging/evaluations/chapter-{c}-eval-raw.json"
        self.cc_raw = f"staging/evaluations/chapter-{c}-content-eval-raw.json"
        self.qj_prev = f"staging/evaluations/chapter-{c}-eval-prev.json"
        self.cc_prev = f"staging/evaluations/chapter-{c}-content-eval-prev.json"
        self.gate = f"staging/state/chapter-{c}-gate.json"
        self.lint = f"staging/lint/chapter-{c}.json"
        self.blacklist = f"staging/lint/chapter-{c}-blacklist.json"
        self.summary = f"staging/summaries/chapter-{c}-summary.md"
        self.delta = f"staging/state/chapter-{c}-delta.json"
        self.final_chapter = f"chapters/chapter-{c}.md"
        self.final_summary = f"summaries/chapter-{c}-summary.md"
        self.final_eval = f"evaluations/chapter-{c}-eval.json"
        self.log = f"logs/chapter-{c}-log.json"

    def manifest(self, role: str) -> str:
        return f"staging/manifests/chapter-{self.chapter:03d}-{role}.json"

    @staticmethod
    def memory(storyline_id: str, staging: bool = True) -> str:
        prefix = "staging/" if staging else ""
        return f"{prefix}storylines/{storyline_id}/memory.md"


# --------------------------------------------------------------------------- checkpoint

def load_checkpoint(root: Path) -> dict:
    cp = load_json(root / CHECKPOINT)
    if not isinstance(cp, dict):
        raise EngineError(
            f"{root} 不是小说项目（缺少 {CHECKPOINT}）",
            "先用 `novel.py init` 创建项目，并按 references/start/ 完成开书流程。",
        )
    return cp


def save_checkpoint(root: Path, cp: dict) -> None:
    cp["schema_version"] = SCHEMA_VERSION
    cp["last_checkpoint_time"] = now_iso()
    write_json(root / CHECKPOINT, cp)


# --------------------------------------------------------------------------- tools

def run_tool(name: str, args: list, cwd: Path, timeout: int = 120) -> Tuple[Optional[Any], Optional[str]]:
    """Run scripts/tools/<name>.py and parse its stdout as JSON. Never raises."""
    script = TOOLS_DIR / f"{name}.py"
    if not script.exists():
        return None, f"tool missing: {script}"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        r = subprocess.run(
            [sys.executable, str(script), *[str(a) for a in args]],
            capture_output=True, text=True, encoding="utf-8", timeout=timeout, cwd=str(cwd), env=env,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"{name}: {e}"
    if r.returncode != 0:
        return None, f"{name}: exit {r.returncode}: {(r.stderr or '').strip()[:300]}"
    try:
        return json.loads(r.stdout), None
    except json.JSONDecodeError as e:
        return None, f"{name}: stdout is not JSON: {e}"
