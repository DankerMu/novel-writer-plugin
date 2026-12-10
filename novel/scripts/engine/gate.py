"""Gate decision: merge QualityJudge + ContentCritic results into one verdict.

Pure functions, no I/O. `decide()` answers "what does this evaluation say";
`route()` answers "given how many revision rounds we already spent, what now".
"""
from __future__ import annotations

from typing import List, Optional

from . import rubric
from .rubric import score_of

SEVERITY = ["pass", "polish", "revise", "pause_for_user", "pause_for_user_force_rewrite"]


def _stricter(*decisions: Optional[str]) -> str:
    return max((d for d in decisions if d in SEVERITY), key=SEVERITY.index)


def high_violations(qj: dict) -> List[dict]:
    cv = qj.get("contract_verification") or {}
    found = []
    for layer in ("l1_checks", "l2_checks", "l3_checks", "ls_checks"):
        for check in cv.get(layer) or []:
            if not isinstance(check, dict):
                continue
            if check.get("status") != "violation" or check.get("confidence") != "high":
                continue
            if layer == "ls_checks" and check.get("constraint_type", "hard") != "hard":
                continue
            found.append(dict(check, layer=layer))
    return found


def platform_gate_failed(qj: dict) -> bool:
    gates = (qj.get("contract_verification") or {}).get("platform_hard_gates") or []
    return any(isinstance(g, dict) and g.get("status") == "fail" for g in gates)


def _any_high(items) -> bool:
    return any(isinstance(i, dict) and i.get("severity") == "high" for i in items or [])


def decide(qj: dict, cc: Optional[dict], *, is_golden: bool = False) -> dict:
    """Evaluate one round. `cc` is None when ContentCritic produced nothing usable."""
    overall = rubric.qj_overall(qj)
    if overall is None:
        raise ValueError("QualityJudge scores are incomplete")
    violations = high_violations(qj)
    platform_fail = platform_gate_failed(qj)
    tonal = score_of((qj.get("scores") or {}).get("tonal_variance"))
    risk_flags: List[str] = list(qj.get("risk_flags") or [])

    # A: QualityJudge. Score bands first; a hard gate then forces *at least* revise
    # (it never softens a pause into a revise).
    if overall >= rubric.THRESHOLDS["pass"]:
        qj_decision = "pass"
    elif overall >= rubric.THRESHOLDS["polish"]:
        qj_decision = "polish"
    elif overall >= rubric.THRESHOLDS["revise"]:
        qj_decision = "revise"
    elif overall >= rubric.THRESHOLDS["pause_for_user"]:
        qj_decision = "pause_for_user"
    else:
        qj_decision = "pause_for_user_force_rewrite"
    if violations or platform_fail or (tonal is not None and tonal < rubric.TONAL_VARIANCE_HARD_GATE):
        qj_decision = _stricter(qj_decision, "revise")

    # B: ContentCritic hard gates (substance, POV boundary, cross-chapter logic)
    substance_violation = pov_violation = logic_violation = substance_severe = False
    substance_overall = engagement = None
    substance_decision = engagement_decision = None
    if cc is None:
        risk_flags.append("content_critic_failed")
    else:
        cs = cc.get("content_substance") or {}
        substance_overall = rubric.cc_substance_overall(cc)
        substance_violation = any(
            (score_of(cs.get(d)) or 0) < rubric.SUBSTANCE_FAIL_BELOW for d in rubric.CC_SUBSTANCE)
        substance_severe = substance_overall is not None and substance_overall < rubric.SUBSTANCE_SEVERE_BELOW
        pov_violation = _any_high(cc.get("pov_boundary_issues"))
        logic_violation = _any_high(cc.get("logic_review"))
        if substance_violation or pov_violation or logic_violation:
            substance_decision = "revise"
        elif substance_severe:
            substance_decision = "pause_for_user"

        # C: reader engagement only ever downgrades
        engagement = score_of((cc.get("reader_evaluation") or {}).get("overall_engagement"))
        if engagement is not None:
            if is_golden and engagement < rubric.GOLDEN_ENGAGEMENT_FLOOR:
                engagement_decision = "revise"
            elif qj_decision == "pass" and engagement < rubric.ENGAGEMENT_POLISH_BELOW:
                engagement_decision = "polish"
            elif qj_decision == "pass" and engagement < rubric.ENGAGEMENT_WARN_BELOW:
                risk_flags.append("low_engagement")

    decision = _stricter(qj_decision, substance_decision, engagement_decision)

    failed_dimensions = [d for d in rubric.QJ_DIMENSIONS
                         if (score_of((qj.get("scores") or {}).get(d)) or 0) < rubric.DIMENSION_FAIL_BELOW] \
        if decision in ("revise", "polish") else []
    failed_tracks = []
    if violations or platform_fail:
        failed_tracks.append("track1")
    if failed_dimensions:
        failed_tracks.append("track2")
    if substance_violation:
        failed_tracks.append("track4")
    if pov_violation:
        failed_tracks.append("track5")
    if logic_violation:
        failed_tracks.append("track6")

    # Revision scope. "full" re-runs the whole evaluation; "targeted" edits the named
    # passages and re-checks only what failed. (The old "trivial" scope is gone: it
    # required overall >= 3.5 with a revise verdict, and every way to get a revise
    # verdict at that score was itself excluded from trivial, so it could never fire.)
    scope = None
    if decision == "revise":
        if violations or platform_fail or substance_severe or overall < rubric.THRESHOLDS["revise"]:
            scope = "full"
        elif not failed_dimensions and not failed_tracks:
            scope = "full"  # nothing specific to aim at (e.g. golden-chapter engagement)
        else:
            scope = "targeted"

    return {
        "decision": decision,
        "overall": overall,
        "qj_decision": qj_decision,
        "substance_decision": substance_decision,
        "engagement_decision": engagement_decision,
        "content_substance_overall": substance_overall,
        "overall_engagement": engagement,
        "high_violations": violations,
        "platform_gate_failed": platform_fail,
        "substance_violation": substance_violation,
        "substance_severe": substance_severe,
        "pov_violation": pov_violation,
        "logic_violation": logic_violation,
        "golden_engagement_fail": bool(is_golden and engagement is not None
                                       and engagement < rubric.GOLDEN_ENGAGEMENT_FLOOR),
        "failed_dimensions": failed_dimensions,
        "failed_tracks": failed_tracks,
        "revision_scope": scope,
        "risk_flags": risk_flags,
    }


def route(result: dict, revision_count: int) -> dict:
    """Turn a verdict into the next pipeline move, honouring the revision budget.

    targeted: one round; if the re-check still asks for a small revision, apply a
    direct fix and force-pass. full: two rounds, then force-pass if nothing hard is
    left, otherwise hand the chapter to the user.
    """
    decision, scope = result["decision"], result["revision_scope"]
    if decision in ("pass", "polish"):
        return {"next": decision, "force_passed": False}
    if decision != "revise":
        return {"next": "pause", "force_passed": False, "reason": decision}
    if scope == "full":
        if revision_count < 2:
            return {"next": "revise", "scope": "full", "force_passed": False}
        hard_left = (result["high_violations"] or result["platform_gate_failed"]
                     or result["overall"] < rubric.THRESHOLDS["revise"]
                     or result["substance_violation"] or result["pov_violation"]
                     or result["logic_violation"] or result["golden_engagement_fail"])
        if hard_left:
            return {"next": "pause", "force_passed": False, "reason": "revision_budget_exhausted"}
        return {"next": "pass", "force_passed": True}
    if revision_count < 1:
        return {"next": "revise", "scope": scope, "force_passed": False}
    return {"next": "direct_fix", "scope": "targeted", "force_passed": True}


def required_fixes(qj: dict, cc: Optional[dict]) -> List[dict]:
    """Merge the fix instructions from both evaluators into one list for the writer."""
    fixes = [dict(f, source=f.get("source", "quality_judge"))
             for f in qj.get("required_fixes") or [] if isinstance(f, dict)]
    for g in (qj.get("contract_verification") or {}).get("platform_hard_gates") or []:
        if isinstance(g, dict) and g.get("status") == "fail":
            fixes.append({"target": g.get("gate_id", "platform_hard_gate"),
                          "instruction": g.get("fix_suggestion") or g.get("detail") or "",
                          "source": "platform_hard_gate"})
    if cc:
        for key, source in (("substance_issues", "content_substance"),
                            ("pov_boundary_issues", "pov_boundary"),
                            ("logic_review", "logic_review")):
            for issue in cc.get(key) or []:
                if isinstance(issue, dict) and issue.get("severity") == "high":
                    problem = issue.get("description") or ""
                    how = issue.get("fix_suggestion") or ""
                    fixes.append({"target": issue.get("location") or source,
                                  "instruction": "；".join(x for x in (problem, how) if x),
                                  "source": source})
        reader = cc.get("reader_evaluation") or {}
        if reader.get("reader_feedback"):
            fixes.append({"target": "reader_feedback", "instruction": str(reader["reader_feedback"]),
                          "source": "reader_evaluation"})
    return fixes
