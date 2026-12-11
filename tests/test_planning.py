"""Tests for the setup / planning side of the engine and for the command line.

Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "novel" / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

import fixture  # noqa: E402
from engine import pipeline, planning  # noqa: E402
from engine.common import EngineError, load_json  # noqa: E402
from test_engine import Roles, cc_eval, qj_eval  # noqa: E402

NOVEL_PY = REPO / "novel" / "scripts" / "novel.py"


def set_checkpoint(root: Path, **fields) -> None:
    path = root / ".checkpoint.json"
    cp = json.loads(path.read_text(encoding="utf-8"))
    cp.update(fields)
    path.write_text(json.dumps(cp, ensure_ascii=False), encoding="utf-8")


def stage_plan(root: Path, first: int, last: int, keep_written: bool = True) -> Path:
    """Put a plan for chapters first..last into staging, the way plot-architect would."""
    stage = root / "工作区/卷/第01卷"
    (stage / "章节契约").mkdir(parents=True, exist_ok=True)
    full = fixture.outline()
    head, *blocks = full.split("\n### ")
    lo = 1 if keep_written else first
    wanted = [b for b in blocks if lo <= int(b.split(" ")[1]) <= last]
    (stage / "大纲.md").write_text(head + "".join("\n### " + b for b in wanted), encoding="utf-8")
    for c in range(first, last + 1):
        (stage / "章节契约" / f"第{c:03d}章.md").write_text(fixture.contract(c), encoding="utf-8")
    (stage / "故事线排期.json").write_text(json.dumps(
        {"active_storylines": ["main-arc"], "convergence_events": []}), encoding="utf-8")
    (stage / "伏笔计划.json").write_text(json.dumps({"foreshadowing": [
        {"id": "F-001", "description": "未结赊账", "scope": "medium", "status": "planned",
         "planted_chapter": 1, "target_resolve_range": [8, 12], "history": []}]}), encoding="utf-8")
    (stage / "新角色.json").write_text(json.dumps(
        [{"name": "湿透的客人", "first_chapter": first, "role": "supporting", "brief": "第一位深夜客人"}],
        ensure_ascii=False), encoding="utf-8")
    return stage


def unplan(root: Path) -> None:
    """Remove the fixture's ready-made volume plan, as if planning had not happened yet."""
    import shutil
    shutil.rmtree(root / "卷/第01卷")


class PlanningCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "novel"

    def manifest(self, role, mode):
        return load_json(self.root / f"工作区/任务清单/任务-{role}-{mode}.json")

    def run_cli(self, *args, project=True):
        cmd = [sys.executable, str(NOVEL_PY), *args] + (["--project", str(self.root)] if project else [])
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8")
        return proc.returncode, json.loads(proc.stdout)


class RoleTasks(PlanningCase):
    def test_world_builder_gets_what_exists_and_a_usable_prompt(self):
        fixture.build_project(self.root, state="QUICK_START")
        action = planning.role_task(self.root, "world-builder", "character-create", request="新增反派「收账人」")
        self.assertEqual(action["action"], "dispatch")
        self.assertNotIn("then", action)
        prompt = action["tasks"][0]["prompt"]
        self.assertIn("roles/world-builder.md", prompt)
        self.assertIn("任务-world-builder-character-create.json", prompt)
        m = self.manifest("world-builder", "character-create")
        self.assertEqual((m["mode"], m["request"]), ("character-create", "新增反派「收账人」"))
        self.assertEqual(m["paths"]["world_rules"], "世界观/规则.json")
        self.assertIn("角色/在场/xu-zhixia.json", m["paths"]["characters"])
        self.assertNotIn("research", m["paths"])            # nothing there, so not listed
        self.assertNotIn("voice_personas", m["paths"])       # only style extraction needs these

    def test_style_extract_carries_user_samples_and_settings(self):
        fixture.build_project(self.root, state="QUICK_START")
        (self.root / "资料").mkdir()
        (self.root / "资料/风格样本-1.md").write_text("样本", encoding="utf-8")
        planning.role_task(self.root, "world-builder", "style-extract",
                           inputs=["资料/风格样本-1.md"], extras={"source_type": "original"})
        m = self.manifest("world-builder", "style-extract")
        self.assertEqual((m["source_type"], m["paths"]["inputs"]), ("original", ["资料/风格样本-1.md"]))
        self.assertEqual(len(m["paths"]["voice_personas"]), 4)
        self.assertTrue(Path(m["paths"]["style_samples_template"]).exists())
        with self.assertRaises(EngineError):
            planning.role_task(self.root, "world-builder", "style-extract", inputs=["资料/nope.md"])

    def test_unknown_mode_and_busy_project_are_refused(self):
        fixture.build_project(self.root)
        with self.assertRaises(EngineError) as ctx:
            planning.role_task(self.root, "world-builder", "terraform")
        self.assertIn("world-init", ctx.exception.hint)
        pipeline.step(self.root, begin_new=True)
        with self.assertRaises(EngineError) as ctx:
            planning.role_task(self.root, "world-builder", "world-update", request="x")
        self.assertIn("正在处理中", ctx.exception.message)

    def test_mini_plan_is_for_quick_start_only(self):
        fixture.build_project(self.root, state="QUICK_START")
        unplan(self.root)
        action = planning.role_task(self.root, "plot-architect", "mini")
        self.assertIn("plan-check", action["then"])
        m = self.manifest("plot-architect", "mini")
        self.assertEqual((m["volume"], m["plan_start"], m["chapter_range"]), (1, 1, [1, 3]))
        self.assertTrue(all(v.startswith("工作区/卷/第01卷/") for v in m["outputs"].values()))
        self.assertNotIn("inherit_mode", m)
        self.assertTrue(Path(m["paths"]["golden_chapter_criteria"]).exists())
        self.assertTrue(m["voice_persona"]["narrator_role"])            # voice beats are written in the book's voice
        set_checkpoint(self.root, orchestrator_state="VOL_PLANNING")
        with self.assertRaises(EngineError):
            planning.role_task(self.root, "plot-architect", "mini")

    def test_volume_plan_after_trial_chapters_extends_instead_of_rebuilding(self):
        fixture.build_project(self.root, 3, state="VOL_PLANNING")
        stale = self.root / "工作区/卷/第01卷/大纲.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("上一次没被采纳的规划", encoding="utf-8")
        planning.role_task(self.root, "plot-architect", "volume", request="节奏再快一点")
        m = self.manifest("plot-architect", "volume")
        self.assertEqual((m["plan_start"], m["suggested_chapters"], m["user_direction"]), (4, "12", "节奏再快一点"))
        self.assertEqual((m["inherit_mode"], m["existing_contracts_range"]), (True, [1, 3]))
        self.assertEqual(m["paths"]["existing_outline"], "卷/第01卷/大纲.md")
        self.assertEqual(len(m["paths"]["chapter_summaries"]), 3)
        self.assertFalse(stale.exists())                     # a regenerated plan starts from a clean staging dir
        set_checkpoint(self.root, orchestrator_state="WRITING")
        with self.assertRaises(EngineError):
            planning.role_task(self.root, "plot-architect", "volume")

    def test_second_volume_gets_the_previous_review(self):
        fixture.build_project(self.root, 12, state="VOL_PLANNING")
        set_checkpoint(self.root, current_volume=2)
        (self.root / "卷/第01卷/卷末回顾.md").write_text("回顾", encoding="utf-8")
        planning.role_task(self.root, "plot-architect", "volume")
        m = self.manifest("plot-architect", "volume")
        self.assertEqual((m["volume"], m["plan_start"]), (2, 13))
        self.assertNotIn("inherit_mode", m)
        self.assertEqual(m["paths"]["prev_volume_review"], "卷/第01卷/卷末回顾.md")
        self.assertTrue(m["outputs"]["outline"].startswith("工作区/卷/第02卷/"))

    def test_suggested_chapters_parsing(self):
        fixture.build_project(self.root)
        brief = self.root / "创作纲领.md"
        for line, expected in (("- **每卷章数**：30-60", "30-60"), ("- **每卷章数**: 25", "25"),
                               ("- **每卷章数**：40 ~ 50 章", "40-50"), ("- **每卷章数**：{chapters_per_volume}", "30-60")):
            brief.write_text("# x\n" + line + "\n", encoding="utf-8")
            self.assertEqual(planning.suggested_chapters(self.root), expected, line)


class VolumePlan(PlanningCase):
    def staged(self, done=3, first=4, last=12, **kw):
        fixture.build_project(self.root, done, state="VOL_PLANNING")
        return stage_plan(self.root, first, last, **kw)

    def errors(self):
        return planning.plan_check(self.root)["errors"]

    def test_good_plan_is_ready_with_a_reviewable_summary(self):
        self.staged()
        action = planning.plan_check_action(self.root)
        self.assertEqual(action["action"], "plan_ready")
        s = action["summary"]
        self.assertEqual((s["chapters"], s["count"], s["active_storylines"]), ([4, 12], 9, ["main-arc"]))
        row = s["chapter_list"][0]
        self.assertEqual((row["chapter"], row["phase"], row["storyline"], row["excitement_type"]),
                         (4, "期待", "main-arc", "cliffhanger"))
        self.assertEqual(s["new_characters"][0]["name"], "湿透的客人")
        self.assertIn("plan-commit", action["then"])

    def test_every_kind_of_broken_plan_is_named(self):
        stage = self.staged()
        outline = stage / "大纲.md"
        good = outline.read_text(encoding="utf-8")
        cases = {
            "缺少第 7 章的章节契约": lambda: (stage / "章节契约/第007章.md").unlink(),
            "连续不跳号": lambda: outline.write_text(good.replace("### 第 6 章", "### 第 60 章"), encoding="utf-8"),
            "第 5 章大纲缺少字段: Arc": lambda: outline.write_text(
                good.replace("- **Arc**: 试用期第 5 夜\n", ""), encoding="utf-8"),
            "Phase 必须是": lambda: outline.write_text(good.replace("- **Phase**: 试探", "- **Phase**: 高潮", 1), encoding="utf-8"),
            "不在 active_storylines 里": lambda: (stage / "故事线排期.json").write_text(
                json.dumps({"active_storylines": ["side-arc"]}), encoding="utf-8"),
            "已写完的章节区块被删掉了: [1, 2, 3]": lambda: stage_plan(self.root, 4, 12, keep_written=False),
            "活跃故事线不能超过 4 条": lambda: (stage / "故事线排期.json").write_text(
                json.dumps({"active_storylines": ["main-arc", "a", "b", "c", "d"]}), encoding="utf-8"),
            "伏笔计划.json 缺失": lambda: (stage / "伏笔计划.json").unlink(),
            "与大纲的 `main-arc` 不一致": lambda: (stage / "章节契约/第004章.md").write_text(
                fixture.contract(4).replace("- **故事线**：main-arc", "- **故事线**：side-arc"), encoding="utf-8"),
            "缺少「验收标准」": lambda: (stage / "章节契约/第004章.md").write_text(
                fixture.contract(4).replace("### 验收标准", "### 标准"), encoding="utf-8"),
        }
        for expected, breakage in cases.items():
            with self.subTest(expected):
                stage_plan(self.root, 4, 12)
                self.assertEqual(self.errors(), [])
                breakage()
                self.assertTrue(any(expected in e for e in self.errors()), self.errors())
        stage_plan(self.root, 4, 12)
        (stage / "大纲.md").unlink()
        self.assertEqual(planning.plan_check_action(self.root)["action"], "blocked")

    def test_chapter_count_outside_the_brief_is_a_warning_not_an_error(self):
        self.staged(last=8)
        result = planning.plan_check(self.root)
        self.assertEqual(result["errors"], [])
        self.assertIn("超出建议范围 12-12", result["warnings"][0])

    def test_commit_adopts_the_plan_and_freezes_written_contracts(self):
        stage = self.staged()
        frozen = self.root / "卷/第01卷/章节契约/第002章.md"
        frozen.write_text("已写章节的契约", encoding="utf-8")
        (stage / "章节契约/第002章.md").write_text("规划师不该改它", encoding="utf-8")
        (self.root / "卷/第01卷/章节契约/第009章.md").unlink()
        done = planning.plan_commit(self.root)
        self.assertEqual((done["action"], done["chapters"], done["state"]), ("plan_committed", [4, 12], "WRITING"))
        self.assertEqual(done["new_characters"][0]["name"], "湿透的客人")
        self.assertEqual(frozen.read_text(encoding="utf-8"), "已写章节的契约")
        self.assertTrue((self.root / "卷/第01卷/章节契约/第009章.md").exists())
        self.assertFalse(stage.exists())
        cp = load_json(self.root / ".checkpoint.json")
        self.assertEqual((cp["orchestrator_state"], cp["current_volume"]), ("WRITING", 1))
        self.assertEqual(pipeline.step(self.root, begin_new=True)["tasks"][0]["role"], "chapter-writer")

    def test_commit_refuses_a_broken_plan(self):
        stage = self.staged()
        (stage / "章节契约/第005章.md").unlink()
        with self.assertRaises(EngineError):
            planning.plan_commit(self.root)
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "VOL_PLANNING")
        self.assertTrue(stage.exists())


class QuickStart(PlanningCase):
    def test_next_step_follows_the_files_on_disk(self):
        import shutil
        fixture.build_project(self.root, state="QUICK_START")
        cp = lambda: load_json(self.root / ".checkpoint.json")  # noqa: E731
        (self.root / "世界观/规则.json").rename(self.root / "rules.bak")
        chars = self.root / "角色/在场"
        chars.rename(self.root / "chars.bak")
        samples = self.root / "风格样本.md"
        samples.rename(self.root / "samples.bak")
        unplan(self.root)
        self.assertEqual(planning.quick_start_next(self.root, cp()), "D:world")
        (self.root / "rules.bak").rename(self.root / "世界观/规则.json")
        self.assertEqual(planning.quick_start_next(self.root, cp()), "D:characters")
        shutil.move(str(self.root / "chars.bak"), str(chars))
        self.assertEqual(planning.quick_start_next(self.root, cp()), "E:style")
        profile = load_json(self.root / "风格指纹.json")
        profile["source_type"] = "write_then_extract"
        (self.root / "风格指纹.json").write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(planning.quick_start_next(self.root, cp()), "F0:mini-plan")      # style is deferred
        stage_plan(self.root, 1, 3)
        planning.plan_commit(self.root)
        self.assertEqual(planning.quick_start_next(self.root, cp()), "F:trial-chapters")
        set_checkpoint(self.root, last_completed_chapter=3)
        self.assertEqual(planning.quick_start_next(self.root, cp()), "G:style-from-trial")
        (self.root / "samples.bak").rename(samples)
        self.assertEqual(planning.quick_start_next(self.root, cp()), "G:wrap-up")
        set_checkpoint(self.root, orchestrator_state="WRITING")
        self.assertIsNone(planning.quick_start_next(self.root, cp()))

    def test_mini_plan_must_be_exactly_the_first_three_chapters(self):
        fixture.build_project(self.root, state="QUICK_START")
        unplan(self.root)
        stage_plan(self.root, 1, 4)
        self.assertTrue(any("必须恰好是第 1-3 章" in e for e in planning.plan_check(self.root)["errors"]))
        stage_plan(self.root, 1, 3)
        (self.root / "工作区/卷/第01卷/章节契约/第004章.md").unlink()
        outline = self.root / "工作区/卷/第01卷/大纲.md"
        outline.write_text(outline.read_text(encoding="utf-8").split("\n### 第 4 章")[0], encoding="utf-8")
        self.assertEqual(planning.plan_check(self.root)["errors"], [])

    def trial_chapter(self, roles_chapter=1, hints=None):
        roles = Roles(self.root, roles_chapter)
        self.assertEqual(pipeline.step(self.root, begin_new=True)["tasks"][0]["role"], "chapter-writer")
        roles.writer(); pipeline.step(self.root)
        roles.refiner(); pipeline.step(self.root)
        roles.judges(); pipeline.step(self.root)
        roles.summarizer(hints=hints)
        return pipeline.step(self.root)

    def test_trial_chapters_run_in_quick_start_and_end_with_trial_done(self):
        fixture.build_project(self.root, state="QUICK_START")
        set_checkpoint(self.root, current_volume=0)
        unplan(self.root)
        stage_plan(self.root, 1, 3)
        outline = self.root / "工作区/卷/第01卷/大纲.md"
        outline.write_text(outline.read_text(encoding="utf-8").split("\n### 第 4 章")[0], encoding="utf-8")
        self.assertEqual(planning.plan_commit(self.root)["state"], "QUICK_START")
        self.assertEqual(load_json(self.root / ".checkpoint.json")["current_volume"], 1)
        for chapter in (1, 2, 3):
            done = self.trial_chapter(chapter)
            self.assertEqual(done["action"], "chapter_done")
            types = [n["type"] for n in done["result"]["notices"]]
            self.assertEqual("trial_done" in types, chapter == 3)
            self.assertNotIn("volume_end", types)
            self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "QUICK_START")
        blocked = pipeline.step(self.root, begin_new=True)                # no chapter 4 planned yet
        self.assertEqual(blocked["action"], "blocked")

    def test_revision_during_trial_returns_to_quick_start(self):
        fixture.build_project(self.root, state="QUICK_START")
        roles = Roles(self.root, 1)
        pipeline.step(self.root, begin_new=True)
        roles.writer(); pipeline.step(self.root)
        roles.refiner(); pipeline.step(self.root)
        roles.judges(cc=cc_eval(substance=2.5)); pipeline.step(self.root)
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "CHAPTER_REWRITE")
        roles.reviser(); pipeline.step(self.root)
        roles.refiner(); pipeline.step(self.root)
        roles.judges(qj=qj_eval()); pipeline.step(self.root)
        roles.summarizer(); pipeline.step(self.root)
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "QUICK_START")

    def test_reset_trial_clears_chapters_and_plan_but_keeps_the_setup(self):
        fixture.build_project(self.root, state="QUICK_START")
        self.trial_chapter(hints=[{"type": "world_rule", "target_id": "W-003", "confidence": "high", "evidence": "e"}])
        rules = lambda: {r["id"]: r["canon_status"] for r in load_json(self.root / "世界观/规则.json")["rules"]}  # noqa: E731
        self.assertEqual(rules()["W-003"], "established")
        pipeline.step(self.root, begin_new=True)                          # chapter 2 left half-done
        out = planning.reset_trial(self.root)
        self.assertEqual((out["action"], out["next_step"]), ("trial_reset", "F0:mini-plan"))
        self.assertEqual(rules()["W-003"], "planned")                    # the upgrade is undone
        w3 = next(r for r in load_json(self.root / "世界观/规则.json")["rules"] if r["id"] == "W-003")
        self.assertEqual((w3["introduced_chapter"], w3["last_verified"]), (None, None))
        for gone in ("正文/第001章.md", "摘要/第001章-摘要.md", "评审/第001章-评审.json",
                     "卷/第01卷/大纲.md", "卷/第01卷/章节契约", "工作区", ".novel.lock",
                     "状态/变更记录.jsonl"):
            self.assertFalse((self.root / gone).exists(), gone)
        for kept in ("世界观/规则.json", "角色/在场/xu-zhixia.json", "风格指纹.json", "风格样本.md", "创作纲领.md"):
            self.assertTrue((self.root / kept).exists(), kept)
        state = load_json(self.root / "状态/当前状态.json")
        self.assertEqual((state["state_version"], state["characters"]), (0, {}))
        self.assertEqual(load_json(self.root / "伏笔/伏笔索引.json"), {"foreshadowing": []})
        cp = load_json(self.root / ".checkpoint.json")
        self.assertEqual((cp["last_completed_chapter"], cp["inflight_chapter"], cp["orchestrator_state"]), (0, None, "QUICK_START"))

    def test_reset_trial_is_refused_once_real_writing_has_started(self):
        fixture.build_project(self.root, 5)
        with self.assertRaises(EngineError):
            planning.reset_trial(self.root)
        self.assertTrue((self.root / "正文/第005章.md").exists())


class VolumeReport(PlanningCase):
    def test_report_numbers(self):
        fixture.build_project(self.root, 12, state="VOL_REVIEW")
        root = self.root
        for chapter, score, extra in ((4, 3.2, {"revisions": 2, "force_passed": True}), (9, 4.6, {"overall_engagement": 4.5})):
            (root / f"评审/第{chapter:03d}章-评审.json").write_text(json.dumps(
                {"metadata": {"gate": dict({"overall": score, "decision": "pass"}, **extra)}}), encoding="utf-8")
        (root / "伏笔/伏笔索引.json").write_text(json.dumps({"foreshadowing": [
            {"id": "F-009", "description": "短线", "scope": "short", "status": "planted", "target_resolve_range": [3, 6]},
            {"id": "F-010", "scope": "long", "status": "planted", "target_resolve_range": [3, 6]}]}), encoding="utf-8")
        (root / "故事线/故事线.json").write_text(json.dumps({
            "storylines": [{"id": "main-arc"}],
            "relationships": [{"from": "main-arc", "to": "side-arc", "bridges": {"shared_foreshadowing": ["F-404", "F-009"]}}]}),
            encoding="utf-8")
        (root / "卷/第01卷/故事线排期.json").write_text(json.dumps({
            "active_storylines": ["main-arc", "side-arc"],
            "convergence_events": [{"chapter_range": [5, 6], "involved_storylines": ["main-arc", "side-arc"]}]}), encoding="utf-8")
        (root / "角色/退场").mkdir()
        (root / "角色/退场/lao-zhou.json").write_text("{}", encoding="utf-8")
        state = load_json(root / "状态/当前状态.json")
        state["characters"]["lao-zhou"] = {"location": "店里"}
        (root / "状态/当前状态.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

        out = planning.volume_report(root)
        r = out["report"]
        self.assertEqual((r["volume"], r["chapters"], r["complete"]), (1, [1, 12], True))
        q = r["quality"]
        self.assertEqual((q["low_chapters"], q["revised_chapters"], q["force_passed_chapters"]), ([4], [4], [4]))
        self.assertEqual(q["average_overall"], round((4.0 * 10 + 3.2 + 4.6) / 12, 2))
        self.assertEqual(q["average_engagement"], 4.5)
        f = r["foreshadowing"]
        self.assertEqual((f["planned_total"], f["never_planted"]), (1, ["F-001"]))
        self.assertEqual([o["id"] for o in f["overdue_short"]], ["F-009"])           # long-scope items never count as overdue
        self.assertEqual([b["foreshadowing"] for b in r["broken_bridges"]], ["F-404"])
        self.assertEqual(r["storyline_rhythm"]["main-arc"], {"appearances": 12, "last_seen": 12, "max_gap": 0})
        self.assertEqual((r["convergence_events"][0]["achieved"], r["convergence_events"][0]["missing"]), (False, ["side-arc"]))
        self.assertEqual(r["state_cleanup"]["retired_characters_removed"], ["lao-zhou"])
        self.assertNotIn("lao-zhou", load_json(root / "状态/当前状态.json")["characters"])
        self.assertEqual(load_json(root / "卷/第01卷/卷末数据.json")["chapters"], [1, 12])

    def test_report_works_mid_volume(self):
        fixture.build_project(self.root, 5)
        r = planning.volume_report(self.root)["report"]
        self.assertEqual((r["chapters"], r["complete"]), ([1, 5], False))


class CommandLine(PlanningCase):
    def test_init_creates_a_project_with_platform_and_voice(self):
        code, out = self.run_cli("init", "--platform", "qidian", "--voice", "austere-narrator")
        self.assertEqual((code, out["action"]), (0, "initialized"))
        profile = load_json(self.root / "风格指纹.json")
        self.assertEqual(profile["platform"], "qidian")
        self.assertTrue(profile["voice_persona"]["narrator_role"])
        self.assertFalse(profile["voice_persona"]["voice_lock"])
        for path in ("创作纲领.md", "用语黑名单.json", "状态/当前状态.json", "伏笔/伏笔索引.json",
                     "故事线/故事线.json", "工作区/任务清单"):
            self.assertTrue((self.root / path).exists(), path)
        code, status = self.run_cli("status")
        self.assertEqual((status["state"], status["quick_start_next"], status["last_completed_chapter"]),
                         ("QUICK_START", "D:world", 0))
        self.assertIsNone(status["title"])                                  # the brief still holds the placeholder
        code, again = self.run_cli("init")
        self.assertEqual((code, again["action"]), (2, "blocked"))

    def test_custom_voice_locks_the_persona_empty(self):
        self.run_cli("init", "--voice", "custom")
        vp = load_json(self.root / "风格指纹.json")["voice_persona"]
        self.assertEqual((vp["voice_lock"], vp["narrator_role"]), (True, None))

    def test_commands_on_a_non_project_say_so(self):
        self.root.mkdir(parents=True)
        code, out = self.run_cli("next", "--begin")
        self.assertEqual((code, out["action"]), (2, "blocked"))
        self.assertIn("init", out["hint"])

    def test_role_task_plan_check_and_commit_through_the_cli(self):
        fixture.build_project(self.root, 3, state="VOL_PLANNING")
        code, out = self.run_cli("role-task", "plot-architect", "--mode", "volume", "--request", "让老周多出场")
        self.assertEqual((code, out["action"]), (0, "dispatch"))
        self.assertEqual(self.manifest("plot-architect", "volume")["user_direction"], "让老周多出场")
        code, out = self.run_cli("plan-check")
        self.assertEqual((code, out["action"]), (0, "blocked"))             # nothing staged yet
        stage_plan(self.root, 4, 12)
        code, out = self.run_cli("plan-check")
        self.assertEqual(out["action"], "plan_ready")
        code, out = self.run_cli("plan-commit")
        self.assertEqual((out["action"], out["state"]), ("plan_committed", "WRITING"))
        code, out = self.run_cli("role-task", "world-builder", "--mode", "style-extract",
                                 "--set", "source_type=reference", "--set", "reference_author=某作者")
        m = self.manifest("world-builder", "style-extract")
        self.assertEqual((m["source_type"], m["reference_author"]), ("reference", "某作者"))

    def test_state_transitions_and_status(self):
        fixture.build_project(self.root, 12, state="VOL_REVIEW")
        code, out = self.run_cli("volume-report")
        self.assertEqual((code, out["action"]), (0, "volume_report"))
        code, out = self.run_cli("state", "--set", "VOL_PLANNING", "--volume", "2")
        self.assertEqual((out["state"], out["current_volume"]), ("VOL_PLANNING", 2))
        code, status = self.run_cli("status")
        self.assertEqual((status["state"], status["current_volume"], status["last_completed_chapter"]), ("VOL_PLANNING", 2, 12))
        self.assertEqual(status["quality"]["average_overall"], 4.0)
        self.assertEqual(status["title"], "夜班便利店")                      # the book's name, not the brief's heading
        self.assertIsNone(status["quick_start_next"])
        code, blocked = self.run_cli("next", "--begin")
        self.assertEqual(blocked["action"], "blocked")
        self.assertIn("vol-planning.md", blocked["hint"])

    def test_info_needs_no_project(self):
        code, out = self.run_cli("info", project=False)
        self.assertEqual(code, 0)
        self.assertTrue(Path(out["roles"]["chapter-writer"]).exists())


class ProjectBuiltFromTheDocs(PlanningCase):
    """A new book is made of files the roles write by following their role files and the templates.
    Build one from exactly those formats (not from the test fixture) and take it to the first chapter."""

    ROLES = REPO / "novel/roles"

    def json_blocks(self, name):
        import re
        text = (self.ROLES / name).read_text(encoding="utf-8")
        out = []
        for block in re.findall(r"```json\n(.*?)```", text, re.S):
            body = "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("//"))
            try:
                out.append(json.loads(body))
            except ValueError:
                pass
        return out

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_from_init_to_the_first_writer_task(self):
        import re
        self.assertEqual(self.run_cli("init", "--platform", "fanqie", "--voice", "austere-narrator")[1]["action"], "initialized")

        # world-builder: rules, storylines, a character, exactly as its role file spells them
        blocks = self.json_blocks("world-builder.md")
        rule = next(b for b in blocks if "rules" in b)["rules"][0]
        self.put("世界观/规则.json", {"rules": [
            dict(rule, id="W-001", category="social", constraint_type="hard", canon_status="established", rule="宗门弟子不得私斗"),
            dict(rule, id="W-002", category="magic_system", constraint_type="hard", canon_status="planned", rule="火系法术在雨天失效")]})
        self.put("故事线/故事线.json", next(b for b in blocks if "storylines" in b))
        character = next(b for b in blocks if "abilities" in b)
        self.put("角色/在场/lin-feng.json", character)
        self.put("角色/在场/lin-feng.md", "# 林枫\n")
        self.assertEqual(self.run_cli("status")[1]["quick_start_next"], "E:style")
        self.put("风格样本.md", "# 风格样本\n")
        self.assertEqual(self.run_cli("status")[1]["quick_start_next"], "F0:mini-plan")

        # plot-architect: outline block from its role file, contracts from the shipped template
        self.assertEqual(self.run_cli("role-task", "plot-architect", "--mode", "mini")[1]["action"], "dispatch")
        task = self.manifest("plot-architect", "mini")
        self.assertEqual(task["paths"]["platform_guide"], str(REPO / "novel/templates/platforms/fanqie.md"))
        doc = (self.ROLES / "plot-architect.md").read_text(encoding="utf-8")
        block = re.search(r"(### 第 C 章: 章名\n.*?)\n\n### 第 C\+1 章", doc, re.S).group(1)
        template = Path(task["paths"]["contract_template"]).read_text(encoding="utf-8")
        outline = "## 第 1 卷大纲\n"
        for n in (1, 2, 3):
            chapter = block.replace("第 C 章", f"第 {n} 章").replace("storyline_id", "main-arc")
            chapter = re.sub(r"(- \*\*TransitionHint\*\*:).*", r"\1", chapter)
            chapter = re.sub(r"(- \*\*Phase\*\*:).*", r"\1 期待", chapter)
            outline += "\n" + chapter + "\n"
            contract = template.replace("{C}", str(n)).replace("{storyline_id}", "main-arc").replace("{角色}", "林枫")
            contract = contract.replace("{F-XXX}", "F-001").replace("{W-XXX}", "W-002" if n == 2 else "W-001")
            contract = re.sub(r"(- \*\*类型\*\*：).*", r"\1cliffhanger", contract)
            self.put(task["outputs"]["contracts_dir"] + f"第{n:03d}章.md", contract)
        self.put(task["outputs"]["outline"], outline)
        self.put(task["outputs"]["storyline_schedule"], {"active_storylines": ["main-arc"], "interleaving_pattern": [],
                                                         "convergence_events": []})
        self.put(task["outputs"]["foreshadowing"], {"foreshadowing": [
            {"id": "F-001", "description": "玉佩的来历", "scope": "short", "status": "planned",
             "planted_chapter": 1, "target_resolve_range": [3, 8], "history": []}]})
        self.put(task["outputs"]["new_characters"], [])
        code, ready = self.run_cli("plan-check")
        self.assertEqual((ready["action"], ready.get("errors")), ("plan_ready", None), ready)
        self.assertEqual(ready["summary"]["chapter_list"][0]["excitement_type"], "cliffhanger")
        self.assertEqual(self.run_cli("plan-commit")[1]["state"], "QUICK_START")
        self.assertEqual(self.run_cli("status")[1]["quick_start_next"], "F:trial-chapters")

        # the first trial chapter gets a writer task that carries what those files said
        code, action = self.run_cli("next", "--begin")
        self.assertEqual((code, action["tasks"][0]["role"]), (0, "chapter-writer"))
        cw = load_json(self.root / "工作区/任务清单/第001章-chapter-writer.json")
        self.assertEqual(cw["storyline_id"], "main-arc")
        self.assertEqual(cw["hard_rules_list"], ["[W-001][social] 宗门弟子不得私斗"])
        self.assertEqual(cw["voice_persona"]["rhetoric_preferences_voice"], ["如同", "似", "犹如"])
        self.assertEqual([f["id"] for f in cw["foreshadowing_tasks"]], ["F-001"])
        self.assertEqual([r["id"] for r in load_json(self.root / cw["paths"]["world_rules"])["rules"]], ["W-001"])
        shown = load_json(self.root / "工作区/上下文/角色/lin-feng.json")
        self.assertEqual((shown["abilities"], len(shown["known_facts"]), shown["relationships"]), ([], 1, []))
        qj = load_json(self.root / "工作区/任务清单/第001章-quality-judge.json")
        self.assertEqual((qj["platform"], qj["is_golden_chapter"], qj["excitement_type"]), ("fanqie", True, ["cliffhanger"]))
        sm = load_json(self.root / "工作区/任务清单/第001章-summarizer.json")
        self.assertEqual({c["target_id"] for c in sm["planned_candidates"]},
                         {"W-002", "lin-feng/abilities/火系法术", "lin-feng/relationships/su-yao"})
        self.assertEqual(sm["entity_id_map"], {"lin-feng": "林枫"})


class DocsMatchTheEngine(unittest.TestCase):
    """The docs are the orchestrator's only interface: every command they spell out must exist."""

    def test_every_command_in_the_docs_is_accepted_by_the_parser(self):
        import re
        import novel as cli
        subs = cli.build_parser()._subparsers._group_actions[0].choices
        docs = [REPO / "novel/SKILL.md", REPO / "README.md"] + sorted((REPO / "novel/references").rglob("*.md")) \
            + sorted((REPO / "novel/roles").glob("*.md"))
        pattern = re.compile(r"(?:^|[`\s（(])(%s)((?: +(?:--?[a-z-]+|[A-Za-z_=-]+|\"[^\"\n]*\"|<[^>\n]*>|\[[^\]\n]*\]|[\w./=-]+))*)"
                             % "|".join(re.escape(n) for n in sorted(subs, key=len, reverse=True)), re.M)
        seen = set()
        for doc in docs:
            for name, rest in pattern.findall(doc.read_text(encoding="utf-8")):
                flags = re.findall(r"(?<![\w-])--[a-z-]+", rest)
                if not flags and name in ("next", "status", "state", "info", "init", "resolve"):
                    words = rest.split()
                    if name != "resolve" or not words:
                        continue                                  # an ordinary English/Chinese word, not a command
                seen.add(name)
                known = subs[name]._option_string_actions
                for flag in flags:
                    self.assertIn(flag, known, f"{doc.name}: `{name}{rest}`")
                if name == "role-task" and rest.split():
                    role = rest.split()[0]
                    self.assertIn(role, planning.ROLE_MODES, f"{doc.name}: `{name}{rest}`")
                    mode = re.search(r"--mode ([a-z-]+)", rest)
                    if mode:
                        self.assertIn(mode.group(1), planning.ROLE_MODES[role], f"{doc.name}: `{name}{rest}`")
                if name == "state":
                    target = re.search(r"--set ([A-Z_]+)", rest)
                    if target:
                        self.assertIn(target.group(1), cli.STATES, f"{doc.name}: `{name}{rest}`")
                if name == "resolve":
                    choice = rest.split()[0]
                    if re.fullmatch(r"[a-z-]+", choice):
                        allowed = next(a.choices for a in subs["resolve"]._actions if a.dest == "choice")
                        self.assertIn(choice, allowed, f"{doc.name}: `{name}{rest}`")
        self.assertTrue({"role-task", "plan-check", "plan-commit", "reset-trial", "volume-report", "state",
                         "resolve", "window-done", "init"} <= seen, seen)

    def test_every_action_the_engine_can_return_is_explained_in_skill_md(self):
        import re
        emitted = set()
        for src in sorted((REPO / "novel/scripts/engine").glob("*.py")) + [NOVEL_PY]:
            emitted |= set(re.findall(r'"action": "([a-z_]+)"', src.read_text(encoding="utf-8")))
        self.assertGreaterEqual(len(emitted), 14)
        skill = (REPO / "novel/SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(a for a in emitted if f"`{a}`" not in skill), [])

    def test_every_mode_and_reference_named_by_the_engine_exists(self):
        for role, modes in planning.ROLE_MODES.items():
            text = (REPO / "novel/roles" / f"{role}.md").read_text(encoding="utf-8")
            for mode in modes:
                self.assertTrue(f"`{mode}`" in text or f'"{mode}"' in text, f"{role}.md does not document mode {mode}")
        import re
        for src in sorted((REPO / "novel/scripts/engine").glob("*.py")) + [NOVEL_PY, REPO / "novel/SKILL.md"]:
            for ref in re.findall(r"references/[\w/-]+\.md", src.read_text(encoding="utf-8")):
                self.assertTrue((REPO / "novel" / ref).exists(), f"{src.name} points to missing {ref}")


class ProjectLayout(PlanningCase):
    """A project's files carry Chinese names. The engine spells them in one table (engine.common),
    project-files.md documents them for people and roles, and the other docs must use the same ones."""

    DOC = REPO / "novel/references/continue/project-files.md"
    SKILL_DOCS = sorted((REPO / "novel").rglob("*.md")) + [REPO / "README.md", REPO / "CLAUDE.md"]

    @staticmethod
    def sample(token):
        """A documented name with its placeholders filled in, so it can be compared as a path."""
        import re
        token = re.sub(r"NNN|\{\w+:03d\}", "001", token)
        token = re.sub(r"NN|\{\w+:02d\}", "01", token)
        return re.sub(r"\{[^}]*\}|\*", "x", token)

    def documented(self):
        import re
        rows = [ln.split("|")[1] for ln in self.DOC.read_text(encoding="utf-8").splitlines() if ln.startswith("| `")]
        names = [n for cell in rows for n in re.findall(r"`([^`]+)`", cell)]
        self.assertGreater(len(names), 35)
        return names

    def covered(self, path, documented):
        """Is this project-relative path one of the documented names (or inside a documented directory)?"""
        import fnmatch
        import re
        for name in documented:
            if name.endswith("/"):
                if path.startswith(name):
                    return True
            elif fnmatch.fnmatchcase(path, re.sub(r"\{[^}]*\}|NNN|NN", "*", name)) or path == self.sample(name):
                return True
        return False

    def engine_names(self):
        from engine import common as L
        names = {v for k, v in vars(L).items() if k.isupper() and isinstance(v, str) and not Path(v).is_absolute()}
        names |= {v for obj in (L.ChapterPaths(1), L.VolumePaths(1)) for v in vars(obj).values() if isinstance(v, str)}
        names |= {L.character_file("x"), L.character_file("x", "md"), L.ChapterPaths.memory("x", staging=False),
                  f"{L.WORLD_DIR}/x.md", f"{L.RESEARCH_DIR}/x.md", f"{L.RETIRED_DIR}/x.json", L.LOCK_DIR + "/",
                  L.VolumePaths(1).contract(1)}
        return names

    def test_names_are_chinese_and_safe_to_type(self):
        import re
        from engine import common as L
        names = self.engine_names() - {L.CHECKPOINT, L.LOCK_DIR, L.LOCK_DIR + "/", L.SLIDING_PENDING}
        for name in sorted(names):
            with self.subTest(name):
                self.assertIsNone(re.search(r"\s|[，。：；（）、「」《》]", name))        # nothing to quote or mistype
                stem = re.sub(r"\.(md|json|jsonl)$|[\dx/.-]", "", name)
                stem = re.sub(r"chapter-writer|style-refiner|quality-judge|content-critic|summarizer", "", stem)
                self.assertRegex(stem, r"^[一-鿿]+$")
        self.assertEqual((L.ChapterPaths(7).final_chapter, L.VolumePaths(2).outline), ("正文/第007章.md", "卷/第02卷/大纲.md"))
        self.assertEqual([L.chapter_of(Path(L.ChapterPaths(n).final_summary).name) for n in (7, 123, 1000)], [7, 123, 1000])
        self.assertIsNone(L.chapter_of("大纲.md"))

    def test_every_file_the_engine_leaves_behind_is_documented(self):
        documented = self.documented()
        fixture.build_project(self.root, 9)                               # settings and plan, as the roles write them
        roles = Roles(self.root, 10)
        self.assertEqual(pipeline.step(self.root, begin_new=True)["tasks"][0]["role"], "chapter-writer")
        roles.writer(); pipeline.step(self.root)
        roles.refiner(); pipeline.step(self.root)
        roles.judges(qj_eval(anti_ai={"blacklist_update_suggestions": [{"phrase": "不禁"}]})); pipeline.step(self.root)
        roles.summarizer()
        self.assertEqual(pipeline.step(self.root)["action"], "chapter_done")
        window = pipeline.step(self.root, begin_new=True)                 # chapter 10 makes the consistency check due
        report = load_json(self.root / "工作区/任务清单/一致性校验.json")["outputs"]["report"]
        (self.root / report).write_text(json.dumps({"alignment_checks": [], "continuity_issues": []}), encoding="utf-8")
        self.assertEqual((window["stage"], pipeline.window_done(self.root)["action"]), ("sliding_window", "window_done"))
        planning.volume_report(self.root)
        fresh = Path(self._tmp.name) / "fresh"
        self.assertEqual(self.run_cli("init", "--project", str(fresh), project=False)[0], 0)
        for root in (self.root, fresh):
            files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            self.assertGreaterEqual(len(files), 8)
            self.assertEqual([f for f in files if not self.covered(f, documented)], [])
        for must in ("正文/第010章.md", "摘要/第010章-摘要.md", "评审/第010章-评审.json", "日志/第010章-日志.json",
                     "状态/变更记录.jsonl", "日志/黑名单建议.jsonl", "日志/一致性/最新.json", "卷/第01卷/卷末数据.json"):
            self.assertTrue((self.root / must).is_file(), must)

    def test_every_documented_name_is_one_the_engine_uses(self):
        import fnmatch
        engine = self.engine_names()
        for name in self.documented():
            sample = self.sample(name)
            hit = any(e == sample or e.startswith(sample) or fnmatch.fnmatchcase(e, sample) for e in engine) \
                if name.endswith("/") else sample in engine
            role_written = sample in ("世界观/资料建议.json", "角色/变更记录.md")   # the engine never touches these two
            self.assertTrue(hit or role_written, f"project-files.md names `{name}`, which the engine does not know")

    def test_every_project_path_in_the_docs_is_a_documented_one(self):
        import re
        from engine import common as L
        documented = self.documented()
        tops = {n.split("/")[0] for n in self.engine_names() if "/" in n} - {L.LOCK_DIR}
        roots = {n for n in self.engine_names() if "/" not in n}
        checked = 0
        for doc in self.SKILL_DOCS:
            for token in re.findall(r"`([^`\s]+)`", doc.read_text(encoding="utf-8")):
                if token.split("/")[0] not in tops and token not in roots:
                    continue
                checked += 1
                path = self.sample(token)
                ok = self.covered(path, documented) or any(self.sample(d).startswith(path) for d in documented)
                self.assertTrue(ok, f"{doc.name} names `{token}`, which project-files.md does not list")
        self.assertGreater(checked, 120)

    def test_no_english_project_name_survives(self):
        import re
        old = re.compile(
            r"staging/|(?<![\w/-])(?:chapters|summaries|evaluations|volumes|storylines|characters|foreshadowing|logs|world"
            r"|research)/|(?<![\w-])state/|chapter-(?:\d{3}|NNN|\{)|vol-(?:\d\d|NN|\{)|chapter-contracts"
            r"|(?<![\w/-])(?:brief|outline|review|memory)\.md|(?<![\w-])style-(?:profile|samples)\b(?!-template)|style-drift\.json"
            r"|(?<![\w-])ai-blacklist\.json|storylines?(?:-spec|-schedule)?\.json|current-state|changelog\.jsonl"
            r"|(?<![\w-])(?:global|latest|report|rules|terminology|relationships|foreshadowing|new-characters)\.json")
        files = [f for f in sorted((REPO / "novel").rglob("*")) if f.suffix in (".md", ".json", ".py")
                 and "__pycache__" not in f.parts] + [REPO / "README.md", REPO / "CLAUDE.md"]
        for path in files:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "TEMPLATES_DIR" in line or "templates/ai-blacklist.json" in line:   # the skill's own template files
                    continue
                hit = old.search(line)
                self.assertIsNone(hit, f"{path.relative_to(REPO)}:{n}: {hit.group(0) if hit else ''}")

    def test_only_path_shaped_names_count_as_a_leak_in_prose(self):
        from engine.common import run_tool
        self.root.mkdir(parents=True)

        def leaks(text):
            (self.root / "c.md").write_text(text, encoding="utf-8")
            data, err = run_tool("lint_meta_leak", ["c.md"], self.root)
            self.assertIsNone(err)
            return [m["text"] for h in data["hits"] if h["category"] == "file_path" for m in h["matches"]]

        prose = ("# 第100章 夜班\n\n许知夏把大纲和规则抄在交班本上，角色表贴在工作区的墙上。\n"
                 "「这一卷的伏笔，」老周翻着日志说，「正文里一个字都不能提。」\n她想起第001章那个雨夜，把故事线又理了一遍。\n")
        self.assertEqual(leaks(prose), [])
        leaked = "详见 工作区/正文/第001章.md 和 卷/第01卷/章节契约/第002章.md，风格指纹.json、用语黑名单.json 里也有。\n"
        self.assertEqual(sorted(set(leaks(leaked))),
                         sorted(["工作区/", "第001章.m", "第002章.m", "第01卷/", "章节契约/", "风格指纹.json", "用语黑名单.json"]))

    def test_a_project_with_the_old_english_layout_is_refused_not_misread(self):
        fixture.build_project(self.root, 3)
        set_checkpoint(self.root, schema_version=3)
        code, out = self.run_cli("status")
        self.assertEqual((code, out["action"]), (2, "blocked"))
        self.assertIn("旧版本", out["say"])
        self.assertIn("project-files.md", out["hint"])


if __name__ == "__main__":
    unittest.main()
