"""Shared helpers: paths, JSON I/O, checkpoint, tool runner."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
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
SCHEMA_VERSION = 4      # 4: project files and directories carry Chinese names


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


# --------------------------------------------------------------------------- project layout
#
# Every file and directory name of a novel project is spelled here and nowhere
# else in the engine. All paths are relative to the project root, "/"-separated.
# references/continue/project-files.md documents the same layout for the roles;
# tests/test_planning.py keeps the two in step.

BRIEF = "创作纲领.md"
STYLE_PROFILE = "风格指纹.json"
STYLE_SAMPLES = "风格样本.md"
BLACKLIST = "用语黑名单.json"
STYLE_DRIFT = "风格漂移.json"
RESEARCH_DIR = "资料"

WORLD_DIR = "世界观"
WORLD_RULES = f"{WORLD_DIR}/规则.json"
TERMINOLOGY = f"{WORLD_DIR}/术语.json"

CHARACTERS_DIR = "角色/在场"
RETIRED_DIR = "角色/退场"
RELATIONSHIPS = "角色/关系.json"

STORYLINES_DIR = "故事线"
STORYLINES = f"{STORYLINES_DIR}/故事线.json"
STORYLINE_SPEC = f"{STORYLINES_DIR}/故事线规范.json"
MEMORY_NAME = "记忆.md"

VOLUMES_DIR = "卷"
CHAPTERS_DIR = "正文"
SUMMARIES_DIR = "摘要"
EVALS_DIR = "评审"
STATE_DIR = "状态"
STATE = f"{STATE_DIR}/当前状态.json"
CHANGELOG = f"{STATE_DIR}/变更记录.jsonl"
FORESHADOWING_DIR = "伏笔"
FORESHADOWING = f"{FORESHADOWING_DIR}/伏笔索引.json"

LOGS_DIR = "日志"
CONTINUITY_DIR = f"{LOGS_DIR}/一致性"
CONTINUITY_LATEST = f"{CONTINUITY_DIR}/最新.json"
UNKNOWN_ENTITIES = f"{LOGS_DIR}/未建档实体.jsonl"
BLACKLIST_SUGGESTIONS = f"{LOGS_DIR}/黑名单建议.jsonl"
SLIDING_PENDING = f"{LOGS_DIR}/.sliding-window-pending.json"

# The workspace. Roles write only here; it mirrors the directories above.
STAGING = "工作区"
LINT_DIR = f"{STAGING}/检查"
MANIFESTS_DIR = f"{STAGING}/任务清单"
CONTEXT_DIR = f"{STAGING}/上下文"
CONTEXT_RULES = f"{CONTEXT_DIR}/世界规则.json"
CONTEXT_CHARACTERS = f"{CONTEXT_DIR}/角色"
CONTEXT_NER = f"{CONTEXT_DIR}/实体"
SLIDING_MANIFEST = f"{MANIFESTS_DIR}/一致性校验.json"


def staged(relpath: str) -> str:
    return f"{STAGING}/{relpath}"


# Where the per-chapter intermediate files live; made at `begin`, swept at commit.
CHAPTER_STAGING_DIRS = (staged(CHAPTERS_DIR), staged(SUMMARIES_DIR), staged(EVALS_DIR), staged(STATE_DIR),
                        staged(LOGS_DIR), LINT_DIR, MANIFESTS_DIR)
PROJECT_DIRS = (CHAPTERS_DIR, SUMMARIES_DIR, EVALS_DIR, LOGS_DIR, STATE_DIR, FORESHADOWING_DIR, STORYLINES_DIR,
                CHARACTERS_DIR, WORLD_DIR, VOLUMES_DIR, staged(STORYLINES_DIR)) + CHAPTER_STAGING_DIRS


def chapter_name(chapter: int) -> str:
    """The stem every per-chapter file name starts with."""
    return f"第{chapter:03d}章"


def chapter_of(filename: str) -> Optional[int]:
    """The chapter a per-chapter file belongs to; the inverse of chapter_name()."""
    m = re.match(r"第(\d+)章", filename)
    return int(m.group(1)) if m else None


def character_file(slug: str, ext: str = "json") -> str:
    return f"{CHARACTERS_DIR}/{slug}.{ext}"


def task_manifest(role: str, mode: str) -> str:
    return f"{MANIFESTS_DIR}/任务-{role}-{mode}.json"


def window_report(volume: int, start: int, end: int) -> str:
    """The sliding-window report as the checker writes it (in the workspace)."""
    return staged(f"{CONTINUITY_DIR}/第{volume:02d}卷-第{start:03d}-{end:03d}章.json")


class VolumePaths:
    """The files of one volume plan; with staging=True, the copy a planner is drafting."""

    OUTLINE = "大纲.md"
    CONTRACTS = "章节契约"
    SCHEDULE = "故事线排期.json"
    FORESHADOWING = "伏笔计划.json"
    NEW_CHARACTERS = "新角色.json"
    REVIEW = "卷末回顾.md"
    REPORT = "卷末数据.json"

    def __init__(self, volume: int, staging: bool = False):
        d = f"{VOLUMES_DIR}/第{volume:02d}卷"
        self.dir = staged(d) if staging else d
        self.outline = f"{self.dir}/{self.OUTLINE}"
        self.contracts_dir = f"{self.dir}/{self.CONTRACTS}"
        self.schedule = f"{self.dir}/{self.SCHEDULE}"
        self.foreshadowing = f"{self.dir}/{self.FORESHADOWING}"
        self.new_characters = f"{self.dir}/{self.NEW_CHARACTERS}"
        self.review = f"{self.dir}/{self.REVIEW}"
        self.report = f"{self.dir}/{self.REPORT}"

    def contract(self, chapter: int, ext: str = "md") -> str:
        return f"{self.contracts_dir}/{chapter_name(chapter)}.{ext}"


class ChapterPaths:
    """All per-chapter file locations, relative to the project root."""

    def __init__(self, chapter: int):
        c = chapter_name(chapter)
        self.chapter = chapter
        self.name = c
        self.draft = staged(f"{CHAPTERS_DIR}/{c}.md")
        self.sr_log = staged(f"{LOGS_DIR}/{c}-润色改动.json")
        self.revision_diff = staged(f"{LOGS_DIR}/{c}-修订对比.json")
        self.qj_raw = staged(f"{EVALS_DIR}/{c}-质量评审.json")
        self.cc_raw = staged(f"{EVALS_DIR}/{c}-内容评审.json")
        self.qj_prev = staged(f"{EVALS_DIR}/{c}-质量评审-上一轮.json")
        self.cc_prev = staged(f"{EVALS_DIR}/{c}-内容评审-上一轮.json")
        self.gate = staged(f"{STATE_DIR}/{c}-门控.json")
        self.lint = f"{LINT_DIR}/{c}.json"
        self.blacklist = f"{LINT_DIR}/{c}-黑名单.json"
        self.summary = staged(f"{SUMMARIES_DIR}/{c}-摘要.md")
        self.delta = staged(f"{STATE_DIR}/{c}-状态增量.json")
        self.ner = f"{CONTEXT_NER}/{c}.json"
        self.final_chapter = f"{CHAPTERS_DIR}/{c}.md"
        self.final_summary = f"{SUMMARIES_DIR}/{c}-摘要.md"
        self.final_eval = f"{EVALS_DIR}/{c}-评审.json"
        self.log = f"{LOGS_DIR}/{c}-日志.json"

    def manifest(self, role: str) -> str:
        return f"{MANIFESTS_DIR}/{self.name}-{role}.json"

    @staticmethod
    def memory(storyline_id: str, staging: bool = True) -> str:
        path = f"{STORYLINES_DIR}/{storyline_id}/{MEMORY_NAME}"
        return staged(path) if staging else path


# What the tamper guard watches: everything a role could be tempted to edit in place.
FORMAL_GLOBS = (f"{CHAPTERS_DIR}/*.md", f"{SUMMARIES_DIR}/*.md", f"{EVALS_DIR}/*.json", STATE, FORESHADOWING,
                ChapterPaths.memory("*", staging=False), WORLD_RULES, character_file("*"),
                f"{VOLUMES_DIR}/*/{VolumePaths.OUTLINE}", f"{VOLUMES_DIR}/*/{VolumePaths.CONTRACTS}/*",
                STYLE_PROFILE)


# --------------------------------------------------------------------------- checkpoint

def load_checkpoint(root: Path) -> dict:
    cp = load_json(root / CHECKPOINT)
    if not isinstance(cp, dict):
        raise EngineError(
            f"{root} 不是小说项目（缺少 {CHECKPOINT}）",
            "先用 `novel.py init` 创建项目，并按 references/start/ 完成开书流程。",
        )
    if int(cp.get("schema_version") or SCHEMA_VERSION) < SCHEMA_VERSION:
        raise EngineError(
            f"{root} 是旧版本创建的项目，目录和文件还是英文名，这一版读不了。",
            "用创建它的那一版继续写；或按 references/continue/project-files.md 把目录和文件改成现在的名字，"
            f"再把 {CHECKPOINT} 里的 schema_version 改成 {SCHEMA_VERSION}。",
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
