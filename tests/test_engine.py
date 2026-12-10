"""Engine tests: gate table, commit mechanics, and the pipeline state machine.

Role outputs are simulated by writing the files a role would write; the engine
itself runs for real against the fixture project.
Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "novel" / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

import fixture  # noqa: E402
from engine import commit as commit_mod  # noqa: E402
from engine import gate, manifest, pipeline, rubric  # noqa: E402
from engine.common import ChapterPaths, EngineError, load_json  # noqa: E402


# ----------------------------------------------------------------- simulated roles

def qj_eval(score=4.2, **over):
    scores = {d: {"score": score, "reason": "r", "evidence": "e"} for d in rubric.QJ_DIMENSIONS}
    for dim, val in (over.pop("dims", {}) or {}).items():
        scores[dim]["score"] = val
    doc = {"chapter": 1, "scores": scores, "required_fixes": over.pop("fixes", []),
           "contract_verification": {"l1_checks": [], "l2_checks": [], "l3_checks": [], "ls_checks": [],
                                     "platform_hard_gates": []}}
    doc["contract_verification"].update(over.pop("cv", {}))
    doc.update(over)
    return doc


def cc_eval(substance=4.0, engagement=4.0, **over):
    doc = {"chapter": 1,
           "content_substance": {d: {"score": substance} for d in rubric.CC_SUBSTANCE},
           "reader_evaluation": {"overall_engagement": engagement, "reader_feedback": "想看下一章"},
           "pov_boundary_issues": [], "logic_review": [], "substance_issues": []}
    doc.update(over)
    return doc


class Roles:
    """Writes what each role would write."""

    def __init__(self, root: Path, chapter: int):
        self.root, self.c = root, ChapterPaths(chapter)

    def _w(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def writer(self, text=None):
        self._w(self.c.draft, text or fixture.sample_chapter(self.c.chapter))

    def reviser(self):
        self.writer()
        self._w(self.c.revision_diff, {"chapter": self.c.chapter, "modified_paragraphs": [3]})

    def refiner(self):
        self._w(self.c.sr_log, {"chapter": self.c.chapter, "total_changes": 0, "changes": []})

    def judges(self, qj=None, cc=None):
        self._w(self.c.qj_raw, qj or qj_eval())
        if cc is not False:
            self._w(self.c.cc_raw, cc or cc_eval())

    def summarizer(self, ops=None, hints=None):
        self._w(self.c.summary, "## 第 %d 章摘要\n\n" % self.c.chapter + "许知夏守住了店规，客人留下一把伞。" * 5)
        self._w(self.c.delta, {
            "chapter": self.c.chapter, "base_state_version": 0, "storyline_id": "main-arc",
            "ops": ops if ops is not None else [
                {"op": "set", "path": "characters.xu-zhixia.location", "value": "便利店收银台"},
                {"op": "foreshadow", "path": "F-001", "value": "planted", "detail": "客人看了交班本"}],
            "canon_hints": hints or []})
        self._w(ChapterPaths.memory("main-arc"), "许知夏知道了两条店规。")


class EngineCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "novel"
        self.addCleanup(self._tmp.cleanup)

    def project(self, done=0, **kw):
        fixture.build_project(self.root, done, **kw)
        return Roles(self.root, done + 1)

    def step(self, begin=False):
        return pipeline.step(self.root, begin_new=begin)

    def roles_of(self, action):
        return [t["role"] for t in action["tasks"]]

    def run_to_eval(self, roles):
        self.assertEqual(self.roles_of(self.step(begin=True)), ["chapter-writer"])
        roles.writer()
        self.assertEqual(self.roles_of(self.step()), ["style-refiner"])
        roles.refiner()
        action = self.step()
        self.assertEqual(sorted(self.roles_of(action)), ["content-critic", "quality-judge"])
        self.assertTrue(action["parallel"])


# ----------------------------------------------------------------- gate

class GateTable(unittest.TestCase):
    CASES = [
        # name, qj, cc, golden, decision, scope
        ("clean pass", qj_eval(4.2), cc_eval(), False, "pass", None),
        ("polish band", qj_eval(3.7), cc_eval(), False, "polish", None),
        ("revise band → targeted", qj_eval(3.6, dims={"pacing": 3.0, "character": 3.2, "plot_logic": 3.0}),
         cc_eval(), False, "revise", "targeted"),
        ("hard gate never softens a pause", qj_eval(2.8, cv={"platform_hard_gates": [{"status": "fail"}]}),
         cc_eval(), False, "pause_for_user", None),
        ("low overall → full", qj_eval(2.8), cc_eval(), False, "pause_for_user", None),
        ("very low → force rewrite", qj_eval(1.5), cc_eval(), False, "pause_for_user_force_rewrite", None),
        ("high-confidence violation → full",
         qj_eval(4.5, cv={"l1_checks": [{"status": "violation", "confidence": "high", "rule": "W-001"}]}),
         cc_eval(), False, "revise", "full"),
        ("medium-confidence violation ignored",
         qj_eval(4.5, cv={"l1_checks": [{"status": "violation", "confidence": "medium"}]}),
         cc_eval(), False, "pass", None),
        ("soft storyline rule ignored",
         qj_eval(4.5, cv={"ls_checks": [{"status": "violation", "confidence": "high", "constraint_type": "soft"}]}),
         cc_eval(), False, "pass", None),
        ("platform hard gate fail → full",
         qj_eval(4.5, cv={"platform_hard_gates": [{"status": "fail"}]}), cc_eval(), False, "revise", "full"),
        ("tonal variance hard gate → targeted", qj_eval(4.5, dims={"tonal_variance": 2.5}),
         cc_eval(), False, "revise", "targeted"),
        ("substance dimension < 3 → targeted", qj_eval(4.5), cc_eval(substance=2.5), False, "revise", "targeted"),
        ("substance severe → full", qj_eval(4.5), cc_eval(substance=1.5), False, "revise", "full"),
        ("POV leak high → targeted", qj_eval(4.5), cc_eval(pov_boundary_issues=[{"severity": "high"}]),
         False, "revise", "targeted"),
        ("logic hole high → targeted", qj_eval(4.5), cc_eval(logic_review=[{"severity": "high"}]),
         False, "revise", "targeted"),
        ("golden chapter low engagement → full", qj_eval(4.5), cc_eval(engagement=2.8), True, "revise", "full"),
        ("normal chapter low engagement → polish", qj_eval(4.5), cc_eval(engagement=2.2), False, "polish", None),
        ("engagement warn only", qj_eval(4.5), cc_eval(engagement=2.8), False, "pass", None),
        ("content critic missing → QJ only", qj_eval(4.5), None, False, "pass", None),
    ]

    def test_table(self):
        for name, qj, cc, golden, decision, scope in self.CASES:
            with self.subTest(name):
                r = gate.decide(qj, cc, is_golden=golden)
                self.assertEqual((r["decision"], r["revision_scope"]), (decision, scope))

    def test_overall_is_recomputed_not_trusted(self):
        r = gate.decide(qj_eval(3.0, overall=4.9), cc_eval())
        self.assertEqual(r["overall"], 3.0)

    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(rubric.QJ_DIMENSIONS.values()), 1.0)
        self.assertAlmostEqual(sum(rubric.CC_SUBSTANCE.values()), 1.0)

    def test_route_budgets(self):
        targeted = gate.decide(qj_eval(4.5), cc_eval(substance=2.5))
        self.assertEqual(gate.route(targeted, 0)["next"], "revise")
        self.assertEqual(gate.route(targeted, 1), {"next": "direct_fix", "scope": "targeted", "force_passed": True})
        full = gate.decide(qj_eval(4.5, cv={"l1_checks": [{"status": "violation", "confidence": "high"}]}), cc_eval())
        self.assertEqual([gate.route(full, n)["next"] for n in (0, 1, 2)], ["revise", "revise", "pause"])
        soft_full = gate.decide(qj_eval(4.5), cc_eval(engagement=2.8), is_golden=True)
        self.assertEqual(gate.route(soft_full, 2)["next"], "pause")  # golden engagement is never force-passed
        self.assertEqual(gate.route(gate.decide(qj_eval(2.5), cc_eval()), 0)["next"], "pause")

    def test_required_fixes_merge(self):
        fixes = gate.required_fixes(
            qj_eval(fixes=[{"target": "paragraph_3", "instruction": "补语癖"}]),
            cc_eval(logic_review=[{"severity": "high", "description": "时间线矛盾"},
                                  {"severity": "low", "description": "忽略"}]))
        self.assertEqual([f["instruction"] for f in fixes], ["补语癖", "时间线矛盾", "想看下一章"])


# ----------------------------------------------------------------- script statistics

class StyleStats(unittest.TestCase):
    def stats(self, body):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.md"
            path.write_text("# 第 1 章\n\n" + body + "\n", encoding="utf-8")
            out = subprocess.run([sys.executable, str(REPO / "novel/scripts/tools/style_stats.py"), str(path)],
                                 stdout=subprocess.PIPE, universal_newlines=True, encoding="utf-8")
        return json.loads(out.stdout)

    def test_simile_candidates_skip_the_obvious_non_similes_and_show_their_context(self):
        s = self.stats("\n\n".join([
            "笔迹看着不像。写完，把「像」字圈起来。墙上挂着一张画像，他似乎没看见，两人长得相似。",   # none of these compares
            "锁芯涩了，拧起来跟咬牙似的。那本账厚得似一块砖。",
            "雨声仿佛有人在屋顶上数钱。他站着，像一根钉进地里的桩子。"]))
        found = [(c["paragraph"], c["word"]) for c in s["simile_candidates"]]
        self.assertEqual(found, [(2, "似的"), (2, "似"), (3, "仿佛"), (3, "像")])
        self.assertIn("咬牙似的", s["simile_candidates"][0]["text"])
        self.assertEqual(s["simile_max_per_paragraph"], 2)
        self.assertGreater(s["simile_per_kchars"], 0)

    def test_plain_prose_has_none(self):
        s = self.stats("他把钥匙放在柜台上。\n\n「明天再说。」她说。")
        self.assertEqual((s["simile_candidates"], s["simile_max_per_paragraph"], s["em_dash_count"]), ([], 0, 0))


# ----------------------------------------------------------------- manifests

class Manifests(EngineCase):
    def test_roles_get_what_they_need_and_nothing_else(self):
        self.project()
        m = manifest.assemble_all(self.root, 1, 1)
        cw, sr, qj, sm = m["chapter-writer"], m["style-refiner"], m["quality-judge"], m["summarizer"]
        self.assertNotIn("ai_blacklist", cw["paths"])            # writer never sees the blacklist
        self.assertIn("ai_blacklist", sr["paths"])
        self.assertEqual(cw["storyline_id"], "main-arc")
        self.assertEqual([r[:7] for r in cw["hard_rules_list"]], ["[W-001]", "[W-002]"])  # planned W-003 withheld
        self.assertEqual(qj["planned_rule_ids"], ["W-003"])
        self.assertTrue(cw["voice_persona"]["narrator_role"])    # default persona fills empty fields
        ids = {c["target_id"] for c in sm["planned_candidates"]}
        self.assertEqual(ids, {"W-003", "xu-zhixia/known_facts/上一任夜班店员的去向"})
        self.assertTrue(all(v.startswith("staging/") for v in cw["outputs"].values()))
        self.assertEqual(m["_meta"]["chapter_end"], fixture.TOTAL_CHAPTERS)
        self.assertIn("不能问对方的名字", cw["hard_rules_list"][0])  # the rule text itself reaches the writer
        self.assertEqual(sm["paths"]["chapter_contract"], "volumes/vol-01/chapter-contracts/chapter-001.md")

    def test_every_role_that_touches_style_shares_one_voice(self):
        self.project()
        m = manifest.assemble_all(self.root, 1, 1)
        voice = m["chapter-writer"]["voice_persona"]
        self.assertTrue(voice["rhythm_accelerators"])
        self.assertEqual(m["style-refiner"]["voice_persona"], voice)
        self.assertEqual(m["quality-judge"]["voice_persona"], voice)

    def test_opening_chapters_are_golden_on_any_platform(self):
        self.project()                                           # the demo project has no platform guide
        self.assertTrue(manifest.assemble_all(self.root, 1, 3)["content-critic"]["is_golden_chapter"])
        self.assertFalse(manifest.assemble_all(self.root, 1, 4)["content-critic"]["is_golden_chapter"])

    def test_character_copies_hide_planned_facts(self):
        self.project()
        manifest.assemble_all(self.root, 1, 1)
        trimmed = load_json(self.root / "staging/context/characters/xu-zhixia.json")
        self.assertEqual(trimmed["known_facts"], [])

    def test_writer_never_sees_a_rule_before_its_chapter(self):
        self.project()
        m = manifest.assemble_all(self.root, 1, 1)
        seen = load_json(self.root / m["chapter-writer"]["paths"]["world_rules"])["rules"]
        self.assertEqual([r["id"] for r in seen], ["W-001", "W-002"])
        self.assertEqual(m["quality-judge"]["paths"]["world_rules"], "world/rules.json")   # the judge checks against all of them
        contract = self.root / "volumes/vol-01/chapter-contracts/chapter-001.md"
        text = contract.read_text(encoding="utf-8")
        self.assertIn("### 世界规则约束", text)
        contract.write_text(text.replace("### 世界规则约束\n", "### 世界规则约束\n- W-003：本章第一次让读者看到赊账的代价\n"), encoding="utf-8")
        m = manifest.assemble_all(self.root, 1, 1)
        seen = load_json(self.root / m["chapter-writer"]["paths"]["world_rules"])["rules"]
        self.assertEqual([r["id"] for r in seen], ["W-001", "W-002", "W-003"])
        self.assertTrue(any(r.startswith("[INTRODUCING][W-003]") for r in m["chapter-writer"]["hard_rules_list"]))

    def test_targeted_revision_turns_on_recheck(self):
        self.project()
        m = manifest.assemble_all(self.root, 1, 1, {"revision_scope": "targeted", "required_fixes": [{"target": "p1"}],
                                                    "failed_dimensions": ["pacing"], "failed_tracks": ["track2"]})
        self.assertTrue(m["quality-judge"]["recheck_mode"] and m["content-critic"]["recheck_mode"])
        self.assertTrue(m["style-refiner"]["lite_mode"])
        self.assertEqual(m["chapter-writer"]["required_fixes"], [{"target": "p1"}])

    def test_missing_contract_is_a_clear_error(self):
        self.project()
        (self.root / "volumes/vol-01/chapter-contracts/chapter-001.md").unlink()
        with self.assertRaises(EngineError) as ctx:
            manifest.assemble_all(self.root, 1, 1)
        self.assertIn("章节契约不存在", ctx.exception.message)


# ----------------------------------------------------------------- pipeline

class Pipeline(EngineCase):
    def test_happy_path_commits_everything(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges()
        self.assertEqual(self.roles_of(self.step()), ["summarizer"])
        roles.summarizer(hints=[{"type": "world_rule", "target_id": "W-003", "confidence": "high", "evidence": "e"}])
        done = self.step()
        self.assertEqual(done["action"], "chapter_done")
        r = done["result"]
        self.assertEqual((r["chapter"], r["gate_decision"], r["revisions"], r["force_passed"]), (1, "pass", 0, False))
        self.assertEqual(r["canon_upgraded"], ["W-003"])
        root = self.root
        self.assertTrue((root / "chapters/chapter-001.md").exists())
        self.assertTrue((root / "summaries/chapter-001-summary.md").exists())
        self.assertTrue((root / "storylines/main-arc/memory.md").exists())
        state = load_json(root / "state/current-state.json")
        self.assertEqual(state["characters"]["xu-zhixia"]["location"], "便利店收银台")
        self.assertEqual((state["state_version"], state["last_updated_chapter"]), (1, 1))
        fs = load_json(root / "foreshadowing/global.json")["foreshadowing"][0]
        self.assertEqual((fs["id"], fs["status"], fs["planted_chapter"], fs["scope"]), ("F-001", "planted", 1, "medium"))
        rules = {r_["id"]: r_["canon_status"] for r_ in load_json(root / "world/rules.json")["rules"]}
        self.assertEqual(rules["W-003"], "established")
        ev = load_json(root / "evaluations/chapter-001-eval.json")
        self.assertEqual(ev["metadata"]["gate"]["overall"], 4.2)
        cp = load_json(root / ".checkpoint.json")
        self.assertEqual((cp["last_completed_chapter"], cp["inflight_chapter"], cp["pipeline_stage"]), (1, None, "committed"))
        self.assertFalse((root / ".novel.lock").exists())
        self.assertEqual(list((root / "staging/chapters").glob("*")), [])
        self.assertEqual(self.step()["action"], "idle")

    def test_resume_reissues_the_same_task(self):
        self.project()
        first, again = self.step(begin=True), self.step()
        self.assertEqual(self.roles_of(first), self.roles_of(again))
        self.assertEqual(first["tasks"][0]["prompt"], again["tasks"][0]["prompt"])

    def test_missing_output_blocks_after_two_attempts(self):
        self.project()
        self.step(begin=True)
        self.step()
        blocked = self.step()
        self.assertEqual((blocked["action"], blocked["stage"]), ("blocked", "drafting"))
        self.assertEqual(self.roles_of(pipeline.resolve(self.root, "retry")), ["chapter-writer"])

    def test_lint_errors_never_reach_the_judges(self):
        roles = self.project()
        self.step(begin=True)
        roles.writer(fixture.sample_chapter(1) + "\n他停住了——然后想起 F-001 的事。\n")
        self.step()
        roles.refiner()
        again = self.step()
        self.assertEqual(self.roles_of(again), ["style-refiner"])
        self.assertIn("error 级", again["tasks"][0]["prompt"])
        roles.refiner()  # still dirty after the second pass: hard stop, the user decides
        ask = self.step()
        self.assertEqual((ask["action"], ask["stage"]), ("ask_user", "lint_blocked"))
        self.assertEqual({e["category"] for e in ask["details"]["errors"]}, {"em_dash", "meta_code"})
        self.assertEqual(self.step()["stage"], "lint_blocked")           # asking again changes nothing
        self.assertFalse((self.root / "staging/evaluations/chapter-001-eval-raw.json").exists())

    def test_lint_block_clears_when_the_user_fixes_the_draft(self):
        roles = self.project()
        self.step(begin=True)
        roles.writer(fixture.sample_chapter(1) + "\n他停住了——然后笑了。\n")
        self.step(); roles.refiner(); self.step(); roles.refiner()
        self.assertEqual(self.step()["stage"], "lint_blocked")
        roles.writer()                                                    # user edits the draft by hand
        self.assertEqual(sorted(self.roles_of(self.step())), ["content-critic", "quality-judge"])

    def test_lint_block_can_be_waived_and_is_recorded(self):
        roles = self.project()
        self.step(begin=True)
        roles.writer(fixture.sample_chapter(1) + "\n他停住了——然后笑了。\n")
        self.step(); roles.refiner(); self.step(); roles.refiner()
        self.assertEqual(self.step()["stage"], "lint_blocked")
        judges = pipeline.resolve(self.root, "waive-lint")
        self.assertEqual(sorted(self.roles_of(judges)), ["content-critic", "quality-judge"])
        self.assertEqual(load_json(self.root / "staging/manifests/chapter-001-quality-judge.json")["lint"]["error_count"], 1)
        roles.judges()
        self.assertEqual(self.roles_of(self.step()), ["summarizer"])
        self.assertIn("format_errors_waived:1", load_json(self.root / "staging/state/chapter-001-gate.json")["risk_flags"])

    def test_polish_pass_is_lint_gated_too(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(qj=qj_eval(3.7))
        self.assertEqual(self.roles_of(self.step()), ["style-refiner"])
        roles.writer(fixture.sample_chapter(1) + "\n“他来了。”\n")      # the polish pass broke the quotes
        roles.refiner(); self.step(); roles.refiner()
        self.assertEqual(self.step()["stage"], "lint_blocked")
        self.assertFalse((self.root / "chapters/chapter-001.md").exists())

    def test_interrupted_commit_is_finished_by_running_again(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer()
        real_move, calls = commit_mod._move, []

        def flaky(root, src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise OSError("disk went away")
            real_move(root, src, dst)

        commit_mod._move = flaky
        try:
            with self.assertRaises(OSError):
                self.step()
        finally:
            commit_mod._move = real_move
        self.assertTrue((self.root / "chapters/chapter-001.md").exists())       # half-committed
        self.assertEqual(load_json(self.root / ".checkpoint.json")["inflight_chapter"], 1)
        done = self.step()
        self.assertEqual(done["action"], "chapter_done")
        state = load_json(self.root / "state/current-state.json")
        self.assertEqual(state["state_version"], 1)                              # ops applied once
        fs = load_json(self.root / "foreshadowing/global.json")["foreshadowing"]
        self.assertEqual((len(fs), len(fs[0]["history"])), (1, 1))
        self.assertEqual(len((self.root / "state/changelog.jsonl").read_text(encoding="utf-8").splitlines()), 1)
        self.assertTrue((self.root / "summaries/chapter-001-summary.md").exists())

    def test_polish_runs_refiner_then_commits_without_reevaluation(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(qj=qj_eval(3.7))
        polish = self.step()
        self.assertEqual(self.roles_of(polish), ["style-refiner"])
        self.assertTrue(load_json(self.root / "staging/manifests/chapter-001-style-refiner.json")["polish_only"])
        roles.refiner()
        self.assertEqual(self.roles_of(self.step()), ["summarizer"])
        roles.summarizer()
        self.assertEqual(self.step()["result"]["gate_decision"], "polish")

    def test_targeted_revision_then_pass(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(cc=cc_eval(substance=2.5, substance_issues=[{"severity": "high", "description": "第二场水"}]))
        revise = self.step()
        self.assertEqual(self.roles_of(revise), ["chapter-writer"])
        cw = load_json(self.root / "staging/manifests/chapter-001-chapter-writer.json")
        self.assertEqual(cw["revision_scope"], "targeted")
        self.assertIn("第二场水", [f["instruction"] for f in cw["required_fixes"]])
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "CHAPTER_REWRITE")
        roles.reviser()
        self.assertEqual(self.roles_of(self.step()), ["style-refiner"])
        roles.refiner()
        recheck = self.step()
        self.assertEqual(sorted(self.roles_of(recheck)), ["content-critic", "quality-judge"])
        qjm = load_json(self.root / "staging/manifests/chapter-001-quality-judge.json")
        self.assertTrue(qjm["recheck_mode"])
        self.assertTrue((self.root / qjm["paths"]["previous_eval"]).exists())
        roles.judges()
        self.assertEqual(self.roles_of(self.step()), ["summarizer"])
        roles.summarizer()
        r = self.step()["result"]
        self.assertEqual((r["gate_decision"], r["revisions"], r["force_passed"]), ("pass", 1, False))
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "WRITING")

    def test_targeted_twice_becomes_direct_fix_and_force_pass(self):
        roles = self.project()
        self.run_to_eval(roles)
        weak = cc_eval(substance=2.5)
        roles.judges(cc=weak)
        self.step()
        roles.reviser(); self.step()
        roles.refiner(); self.step()
        roles.judges(cc=weak)
        fix = self.step()
        self.assertEqual(self.roles_of(fix), ["chapter-writer"])
        self.assertTrue(load_json(self.root / "staging/manifests/chapter-001-chapter-writer.json")["direct_fix"])
        roles.reviser(); self.assertEqual(self.roles_of(self.step()), ["style-refiner"])
        roles.refiner(); self.assertEqual(self.roles_of(self.step()), ["summarizer"])
        roles.summarizer()
        r = self.step()["result"]
        self.assertEqual((r["force_passed"], r["revisions"]), (True, 2))

    def test_full_revision_exhausted_asks_the_user(self):
        roles = self.project()
        self.run_to_eval(roles)
        bad = qj_eval(4.5, cv={"l1_checks": [{"status": "violation", "confidence": "high", "rule": "W-001"}]})
        for _ in range(2):
            roles.judges(qj=bad)
            self.assertEqual(self.roles_of(self.step()), ["chapter-writer"])
            roles.reviser(); self.step()
            roles.refiner(); self.step()
        roles.judges(qj=bad)
        ask = self.step()
        self.assertEqual(ask["action"], "ask_user")
        self.assertEqual(len(ask["options"]), 3)
        self.assertEqual(self.step()["action"], "ask_user")  # stays paused until the user decides
        self.assertEqual(self.roles_of(pipeline.resolve(self.root, "accept")), ["summarizer"])
        roles.summarizer()
        self.assertTrue(self.step()["result"]["force_passed"])

    def test_user_rewrite_starts_the_chapter_over(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(qj=qj_eval(2.5))
        self.assertEqual(self.step()["action"], "ask_user")
        again = pipeline.resolve(self.root, "rewrite")
        self.assertEqual(self.roles_of(again), ["chapter-writer"])
        self.assertFalse((self.root / "staging/chapters/chapter-001.md").exists())

    def test_content_critic_failure_degrades_to_qj_only(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(cc=False)
        self.assertEqual(self.roles_of(self.step()), ["content-critic"])  # only the missing one is re-run
        self.assertEqual(self.roles_of(self.step()), ["summarizer"])     # second miss: go on without it
        gate_rec = load_json(self.root / "staging/state/chapter-001-gate.json")
        self.assertIn("content_critic_failed", gate_rec["risk_flags"])

    def test_writing_outside_staging_blocks_commit(self):
        roles = self.project(done=2)
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer()
        (self.root / "chapters/chapter-001.md").write_text("被子智能体直接改掉了", encoding="utf-8")
        with self.assertRaises(EngineError) as ctx:
            self.step()
        self.assertIn("modified: chapters/chapter-001.md", ctx.exception.message)
        self.assertEqual(pipeline.resolve(self.root, "accept-changes")["action"], "chapter_done")

    def test_begin_refused_outside_writing_state(self):
        self.project(state="VOL_PLANNING")
        blocked = self.step(begin=True)
        self.assertEqual(blocked["action"], "blocked")
        self.assertIn("VOL_PLANNING", blocked["say"])

    def test_bad_ops_are_dropped_not_fatal(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer(ops=[{"op": "set", "path": "nonsense.x", "value": 1},
                              {"op": "inc", "path": "characters.xu-zhixia.shifts", "value": 1},
                              {"op": "add", "path": "characters.xu-zhixia.items", "value": "旧伞"},
                              {"op": "bogus", "path": "a.b", "value": 1}])
        self.assertEqual(self.step()["action"], "chapter_done")
        me = load_json(self.root / "state/current-state.json")["characters"]["xu-zhixia"]
        self.assertEqual((me["shifts"], me["items"]), (1, ["旧伞"]))
        self.assertNotIn("nonsense", load_json(self.root / "state/current-state.json"))

    def test_words_the_voice_asks_for_are_not_treated_as_ai_tells(self):
        roles = self.project()
        banned, asked_for = "难以形容", "不禁"                  # both blacklisted; 不禁 is also one of the default voice's words
        self.assertTrue({banned, asked_for} <= set(load_json(self.root / "ai-blacklist.json")["words"]))
        self.step(begin=True)
        text = fixture.sample_chapter(1)
        roles.writer(text + f"\n\n她{asked_for}后退半步。{banned}，店里安静下来。\n")
        action = self.step()
        sr = load_json(self.root / "staging/manifests/chapter-001-style-refiner.json")
        effective = load_json(self.root / sr["paths"]["ai_blacklist"])
        self.assertIn(asked_for, effective["whitelist"])
        self.assertIn(asked_for, effective["voice_persona_exempt"])
        hits = load_json(self.root / sr["paths"]["lint_report"])["blacklist"]
        self.assertEqual([h["word"] for h in hits["hits"]], [banned])
        self.assertNotIn(asked_for, load_json(self.root / "ai-blacklist.json").get("whitelist") or [])  # project file untouched
        self.assertTrue(action["then"].startswith(("python3 \"", "python \"")))   # no machine-specific interpreter path

    def test_a_rule_the_contract_introduces_becomes_canon_when_the_chapter_is_in(self):
        roles = self.project()
        contract = self.root / "volumes/vol-01/chapter-contracts/chapter-001.md"
        contract.write_text(contract.read_text(encoding="utf-8").replace(
            "### 世界规则约束\n", "### 世界规则约束\n- W-003：本章第一次让读者看到赊账的代价\n"), encoding="utf-8")
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer()                                         # the summarizer says nothing about the rule
        done = self.step()
        self.assertEqual(done["result"]["canon_upgraded"], ["W-003"])
        rule = next(r for r in load_json(self.root / "world/rules.json")["rules"] if r["id"] == "W-003")
        self.assertEqual((rule["canon_status"], rule["introduced_chapter"], rule["last_verified"]), ("established", 1, 1))
        self.step(begin=True)                                      # and the next chapter's writer is told about it
        cw = load_json(self.root / "staging/manifests/chapter-002-chapter-writer.json")
        self.assertTrue(any(r.startswith("[W-003]") for r in cw["hard_rules_list"]))

    def test_planned_planting_that_nobody_recorded_is_reported(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer(ops=[{"op": "set", "path": "characters.xu-zhixia.location", "value": "便利店收银台"}])
        done = self.step()
        self.assertEqual(done["result"]["foreshadowing_not_planted"], ["F-001"])
        notice = next(n for n in done["result"]["notices"] if n["type"] == "foreshadowing_not_planted")
        self.assertEqual(notice["ids"], ["F-001"])
        self.assertEqual(load_json(self.root / "logs/chapter-001-log.json")["foreshadowing_not_planted"], ["F-001"])

    def test_advancing_an_untracked_foreshadowing_does_not_invent_a_planting(self):
        roles = self.project(3)
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer(ops=[{"op": "foreshadow", "path": "F-777", "value": "advanced", "detail": "d"}])
        done = self.step()
        item = next(i for i in load_json(self.root / "foreshadowing/global.json")["foreshadowing"] if i["id"] == "F-777")
        self.assertEqual((item["status"], item.get("planted_chapter"), item["scope"], item["description"]),
                         ("advanced", None, "medium", "F-777"))
        self.assertEqual(item["planted_storyline"], "main-arc")
        self.assertEqual(done["result"]["storyline_id"], "main-arc")
        self.assertNotIn("foreshadowing_not_planted", [n["type"] for n in done["result"]["notices"]])

    def test_blacklist_suggestions_are_logged_not_applied(self):
        roles = self.project()
        self.run_to_eval(roles)
        roles.judges(qj=qj_eval(anti_ai={"blacklist_update_suggestions": [
            {"phrase": "值得一提的是", "count_in_chapter": 3, "examples": ["a"], "confidence": "high"}]}))
        self.step(); roles.summarizer(); self.step()
        logged = [json.loads(x) for x in (self.root / "logs/blacklist-suggestions.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["phrase"], x["chapter"]) for x in logged], [("值得一提的是", 1)])
        self.assertNotIn("值得一提的是", load_json(self.root / "ai-blacklist.json")["words"])

    def test_volume_end_moves_to_review(self):
        roles = self.project(done=fixture.TOTAL_CHAPTERS - 1)
        (self.root / commit_mod.SLIDING_PENDING).unlink(missing_ok=True)
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer()
        done = self.step()
        self.assertEqual(load_json(self.root / ".checkpoint.json")["orchestrator_state"], "VOL_REVIEW")
        self.assertIn("volume_end", [n["type"] for n in done["result"]["notices"]])


class SlidingWindow(EngineCase):
    def write_tenth_chapter(self):
        roles = self.project(done=9)
        self.run_to_eval(roles)
        roles.judges(); self.step()
        roles.summarizer()
        return self.step()

    def test_window_blocks_the_next_chapter_until_done(self):
        done = self.write_tenth_chapter()
        types = [n["type"] for n in done["result"]["notices"]]
        self.assertIn("sliding_window", types)
        self.assertIn("quality_brief", types)
        action = self.step(begin=True)
        self.assertEqual((action["stage"], self.roles_of(action)), ("sliding_window", ["continuity-checker"]))
        self.assertIn("window-done", action["then"])
        m = load_json(self.root / "staging/manifests/sliding-window.json")
        self.assertEqual((m["window"]["start"], m["window"]["end"], len(m["paths"]["chapters"])), (1, 10, 10))
        self.assertEqual(pipeline.window_done(self.root)["action"], "blocked")  # no report yet
        self.assertEqual(self.step(begin=True)["stage"], "sliding_window")

        target = self.root / "chapters/chapter-007.md"
        unique = "许知夏数到第 5 件货"
        self.assertEqual(target.read_text(encoding="utf-8").count(unique), 1)
        report = {"window": m["window"], "alignment_checks": [
                      {"chapter": 3, "check_type": "contract_event_missing", "detail": "事件缺失",
                       "severity": "high", "auto_fixable": False}],
                  "continuity_issues": [
                      {"chapter_range": [6, 7], "issue_type": "character_position", "detail": "位置断裂",
                       "severity": "medium", "auto_fixable": True, "fix_chapter": 7,
                       "current_text": unique, "suggested_fix": "许知夏从仓库回来，数到第 5 件货"},
                      {"chapter_range": [8, 8], "issue_type": "timeline_contradiction", "detail": "找不到原文",
                       "severity": "medium", "auto_fixable": True, "fix_chapter": 8,
                       "current_text": "正文里没有这句话", "suggested_fix": "x"}]}
        (self.root / m["outputs"]["report"]).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        out = pipeline.window_done(self.root)
        self.assertEqual((out["action"], out["issues_total"], len(out["auto_fixed"]), len(out["needs_user"])),
                         ("window_done", 3, 1, 2))
        self.assertIn("许知夏从仓库回来", target.read_text(encoding="utf-8"))
        self.assertTrue((self.root / "logs/continuity/latest.json").exists())
        self.assertEqual(self.roles_of(self.step(begin=True)), ["chapter-writer"])  # auto-fix is not "tampering"




class StyleDrift(EngineCase):
    """Baseline here is the profile's avg_sentence_length (the fixture has too few samples to measure)."""
    LONG = "许知夏把计算器往里推了推然后抬头看了一眼门口那只永远在滴水的伞桶又低头继续数货架上剩下的那几桶泡面顺手把标价签一张一张重新贴正。"
    SHORT = "许知夏把扫码枪往柜台上一磕没有抬头看他。"   # 19 chars, baseline is 18

    def chapters(self, first, last, sentence):
        for c in range(first, last + 1):
            (self.root / f"chapters/chapter-{c:03d}.md").write_text(
                "# 第 %d 章\n\n" % c + (sentence + "\n\n") * 60, encoding="utf-8")

    def test_steady_style_leaves_no_file(self):
        from engine import maintenance
        fixture.build_project(self.root, 5)
        self.chapters(1, 5, self.SHORT)
        self.assertIsNone(maintenance.style_drift_check(self.root, 5))
        self.assertFalse((self.root / "style-drift.json").exists())

    def test_commit_reports_drift(self):
        roles = self.project(done=4)        # fixture filler sentences are about twice the baseline
        self.run_to_eval(roles)
        roles.judges(); self.step(); roles.summarizer()
        notices = {n["type"]: n for n in self.step()["result"]["notices"]}
        self.assertEqual(notices["style_drift"]["status"], "drifting")
        self.assertTrue(load_json(self.root / "style-drift.json")["active"])

    def test_drift_is_detected_injected_and_cleared(self):
        from engine import maintenance
        fixture.build_project(self.root, 10)
        self.chapters(1, 5, self.LONG)
        notice = maintenance.style_drift_check(self.root, 5)
        self.assertEqual((notice["type"], notice["status"]), ("style_drift", "drifting"))
        drift = load_json(self.root / "style-drift.json")
        self.assertIn("短句", drift["drifts"][0]["directive"])
        m = manifest.assemble_all(self.root, 1, 11)
        self.assertEqual(m["chapter-writer"]["style_drift_directives"], [drift["drifts"][0]["directive"]])
        self.assertIsNone(maintenance.style_drift_check(self.root, 7))           # only every 5 chapters
        self.chapters(6, 10, self.SHORT)
        cleared = maintenance.style_drift_check(self.root, 10)
        self.assertEqual((cleared["status"], cleared["reason"]), ("cleared", "metrics_recovered"))
        self.assertFalse(load_json(self.root / "style-drift.json")["active"])
        self.assertNotIn("style_drift_directives", manifest.assemble_all(self.root, 1, 11)["chapter-writer"])

    def test_stale_correction_times_out(self):
        from engine import maintenance
        fixture.build_project(self.root, 25)
        self.chapters(1, 25, self.SHORT.replace("没有抬头看他", "没有抬头看他一眼就是了"))   # 24 chars: +33%
        self.assertEqual(maintenance.style_drift_check(self.root, 5)["status"], "drifting")
        for c in (10, 15, 20):
            self.assertEqual(maintenance.style_drift_check(self.root, c)["status"], "drifting")
        self.assertEqual(load_json(self.root / "style-drift.json")["detected_chapter"], 5)
        timed_out = maintenance.style_drift_check(self.root, 25)                # 20 chapters without recovery
        self.assertEqual((timed_out["status"], timed_out["reason"]), ("cleared", "stale_timeout"))
        self.assertFalse(load_json(self.root / "style-drift.json")["active"])


class RoleDocs(unittest.TestCase):
    """The JSON examples in the role files must be accepted by the engine that reads them."""
    ROLES = REPO / "novel" / "roles"

    def examples(self, name):
        import re
        text = (self.ROLES / name).read_text(encoding="utf-8")
        return [json.loads(block) for block in re.findall(r"```json\n(.*?)```", text, re.S)]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.c = ChapterPaths(12)

    def put(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_judge_examples_validate_and_gate(self):
        from engine import validate
        qj = next(e for e in self.examples("quality-judge.md") if "scores" in e)
        cc = next(e for e in self.examples("content-critic.md") if "content_substance" in e)
        self.put(self.c.qj_raw, qj); self.put(self.c.cc_raw, cc)
        self.assertEqual(validate.quality_judge(self.root, 12), [])
        self.assertEqual(validate.content_critic(self.root, 12), [])
        result = gate.decide(qj, cc)
        self.assertEqual(result["decision"], "revise")                 # the CC example has a 2.5 dimension
        self.assertEqual(result["failed_tracks"], ["track4"])
        fixes = gate.required_fixes(qj, cc)
        self.assertTrue(all(f["instruction"] and f["target"] for f in fixes))
        self.assertIn("paragraph_12-15", [f["target"] for f in fixes])

    def test_issue_examples_have_the_fields_the_gate_reads(self):
        for ex in self.examples("content-critic.md"):
            if "severity" in ex:
                self.assertTrue({"location", "description", "fix_suggestion"} <= set(ex), ex)

    def test_summarizer_example_validates_and_commits_cleanly(self):
        from engine import validate
        delta = next(e for e in self.examples("summarizer.md") if "ops" in e)
        ops, problems = validate.delta_ops(delta)
        self.assertEqual((len(ops), problems), (5, []))
        self.put(self.c.summary, "## 第 12 章摘要\n\n" + "许知夏守住了店规。" * 10)
        self.put(self.c.delta, delta)
        self.put(ChapterPaths.memory(delta["storyline_id"]), "记忆")
        self.assertEqual(validate.summarizer(self.root, 12), [])
        state = {"characters": {"character-id": {"items": ["硬币"]}}}
        commit_mod.apply_ops(state, ops)
        self.assertEqual(state["characters"]["character-id"],
                         {"items": ["旧伞"], "location": "新值", "injuries": 1})

    def test_continuity_example_validates(self):
        from engine import validate
        report = next(e for e in self.examples("continuity-checker.md") if "continuity_issues" in e)
        self.assertEqual(validate.continuity_report(report), [])

    def test_role_files_carry_no_host_specific_wording(self):
        import re
        banned = re.compile(r"Read 工具|Task\b|AskUserQuestion|CLAUDE_PLUGIN_ROOT|/novel:|入口 Skill|Codex|codex|\ufffd|^---\nname:", re.M)
        for path in sorted(self.ROLES.glob("*.md")):
            with self.subTest(path.name):
                self.assertIsNone(banned.search(path.read_text(encoding="utf-8")))

    def test_nothing_in_the_skill_names_a_host_a_model_or_the_old_plugin(self):
        import re
        banned = re.compile(r"/novel:|插件|plugin|CLAUDE_|AskUserQuestion|subagent_type|TodoWrite|\bClaude\b|\bOpus\b|\bSonnet\b|"
                            r"\bHaiku\b|\bGPT\b|[Cc]odex|\bGemini\b|\w\.sh\b|bash wrapper|\bjq\b|Mode \d|\ufffd")
        skill = self.ROLES.parent
        files = [f for f in sorted(skill.rglob("*")) if f.suffix in (".md", ".json", ".py") and "__pycache__" not in f.parts]
        self.assertGreater(len(files), 40)
        for path in files:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                hit = banned.search(line)
                self.assertIsNone(hit, f"{path.relative_to(skill)}:{n}: {hit.group(0) if hit else ''}")


if __name__ == "__main__":
    unittest.main()
