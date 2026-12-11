# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A portable Agent Skill for Chinese web novel (网文) writing. One directory (`novel/`) in the open `SKILL.md` format: role definitions + a stdlib-only Python engine. It targets general agent tools (Open WebUI, WorkBuddy, Kimi Work, Antigravity, Claude Code), so nothing in `novel/` may depend on a host-specific mechanism: no plugin manifest, no hooks, no registered agents, no host tool names, no model names.

## Commands

```bash
python3 -m unittest discover -s tests            # engine tests (offline, no model calls)
python3 tests/fixture.py <dir> [chapters_done]   # build a demo novel project
python3 novel/scripts/novel.py <command> --project <dir>
```

Engine commands: `init`, `next [--begin]`, `resolve <choice>`, `window-done`, `status`, `role-task`, `plan-check`, `plan-commit`, `volume-report`, `state`, `reset-trial`, `info`. Each prints one JSON object with an `action` field.

CI (`.github/workflows/docs-ci.yml`): unit tests + markdownlint + lychee.

## Architecture

### Three parts

| Part | Where | Does |
|------|-------|------|
| Engine | `novel/scripts/novel.py`, `novel/scripts/engine/` | State machine, manifests, lint, gate, commit, planning checks. Everything deterministic |
| Roles | `novel/roles/*.md` | Creative and judgement work, each in an isolated sub-task |
| Orchestrator | the host agent, following `novel/SKILL.md` | Runs `next`, dispatches the returned tasks verbatim, relays decisions to the user |

The orchestrator never decides what comes next and never writes prose; the roles never run scripts; the engine never calls a model.

### Engine modules (`novel/scripts/engine/`)

- `common.py` — the project layout table (every file and directory name of a novel project, `ChapterPaths`, `VolumePaths`), checkpoint, JSON helpers, `run_tool`
- `manifest.py` — per-role task manifests (inline computed values + file paths)
- `validate.py` — validators for what roles write into `工作区/`
- `rubric.py` / `gate.py` — dimensions, weights, thresholds; gate decision and revision routing (pure functions)
- `pipeline.py` — the chapter state machine (`step`, `resolve`, sliding window)
- `commit.py` — the only writer of `正文/`, `摘要/`, `评审/`, `状态/`, `伏笔/`
- `maintenance.py` — style-drift detection
- `planning.py` — setup/planning tasks, volume plan check and adoption, volume report, trial reset

### Single-chapter pipeline

`drafting (chapter-writer) → lint → refining (style-refiner) → lint → refined (quality-judge ∥ content-critic) → gate → [revising | polish | paused] → summarizing (summarizer) → commit`

- Stage completion is detected from expected output files; an interrupted run resumes by calling `next` again
- Lint error-level hits (format, meta leak) are a hard gate before evaluation and before commit
- Gate: weighted overall of 5 QJ dimensions; ≥4.0 pass, 3.5–3.9 polish, 3.0–3.4 revise, <3.0 pause. Hard gates force at least revise: high-confidence contract violation, platform hard gate fail, tonal_variance < 3.0, any substance dimension < 3.0, high-severity POV/logic issue, golden-chapter engagement < 3.0
- Revision: `targeted` (1 round, recheck only what failed, then direct fix + force pass) or `full` (max 2 rounds, then force pass if no hard failure remains, else pause for user)
- Sliding-window consistency check every 5 chapters from chapter 10; blocks the next chapter until done
- Commit refuses if committed files changed outside `工作区/` since the chapter began (snapshot comparison)

### Project state

`.checkpoint.json`: `orchestrator_state` (QUICK_START / VOL_PLANNING / WRITING / CHAPTER_REWRITE / VOL_REVIEW), `current_volume`, `last_completed_chapter`, `pipeline_stage`, `inflight_chapter`, revision bookkeeping. Project file layout: `novel/references/continue/project-files.md`.

### Spec layers

World rules (`世界观/规则.json`), character contracts (`角色/在场/*.json`), chapter contracts (`卷/第NN卷/章节契约/`), storyline specs (`故事线/`). Rules and character facts carry `canon_status` planned/established; planned entries are withheld from the writer until a chapter contract introduces them, and are upgraded at commit: a rule when the chapter contract named it for introduction, any entry when the summarizer names its exact id with high confidence. The writer only ever reads a filtered copy of the rules and character contracts (`工作区/上下文/`).

## Conventions

- **Portability first**: wording in `novel/` must be host-neutral. Say "子任务" not a tool name; no `Read`/`Task`/`AskUserQuestion`, no `/slash:commands`, no model names. `tests/test_engine.py::RoleDocs` enforces part of this
- **Role files are contracts**: JSON examples in `novel/roles/*.md` are fed through the engine's validators by the tests. Change the engine and the example together
- **Manifests**: project files as paths relative to the project root; files shipped with the skill as absolute paths; every pipeline role gets an `outputs` block under `工作区/`
- **Scores**: the engine recomputes every aggregate. Never trust a total or a recommendation from a model
- **Python**: 3.8+, standard library only. No bash, no jq
- **Project file names are Chinese and live in one table**: the "project layout" section of `engine/common.py`. No other engine module or tool spells a project path; `references/continue/project-files.md` documents the same names and `tests/test_planning.py::ProjectLayout` keeps table, docs and the files the engine actually writes in step. The skill's own files, JSON keys, role ids, states, CLI commands and the dotfiles (`.checkpoint.json`, `.novel.lock/`) stay English; character files and storyline directories are named by their id (slug)
- File naming: `正文/第{C:03d}章.md`, `卷/第{V:02d}卷/`, `评审/第{C:03d}章-评审.json`, `摘要/第{C:03d}章-摘要.md`. Names must stay path-safe: no spaces, no full-width punctuation, ASCII zero-padded numbers
- Dialogue uses corner brackets （「」）; em dashes are banned in prose (enforced by `tools/lint_format.py`)

## Legacy

`eval/`, `scripts/` (calibration and regression tooling) were written for the previous 9-dimension rubric and have not been adapted. `docs/dr-workflow/`, `openspec/`, `plugin-patch-plan.md` are historical design records of the former Claude Code plugin.
