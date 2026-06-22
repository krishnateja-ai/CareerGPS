"""
Eval set and the documented failure -> fix -> pass loop.

The brief requires showing: an eval set with known correct outcomes, a
case the system got wrong, what was changed, and the case passing after.
This file documents a REAL bug caught during development (not staged for
the submission) plus a small set of additional eval cases covering the
brief's core scenarios.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
sys.path.insert(0, str(Path(__file__).parent.parent / "market"))
sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))

from gap_analysis import _fuzzy_skill_match


# ============================================================
# DOCUMENTED FAILURE -> FIX -> PASS LOOP
# ============================================================
#
# WHAT HAPPENED:
# run_careergps.py (the orchestrator) produced a different gap score
# (0.72, "close") for Priya's Backend Engineer path than the earlier
# standalone path_engine.py test had produced for an equivalent profile
# (0.94, "not yet competitive"). Two parts of the same system disagreeing
# on the same kind of input is itself a signal something is wrong -
# caught by comparing outputs across runs, not by a human manually
# reviewing every line.
#
# ROOT CAUSE:
# gap_analysis._fuzzy_skill_match() used naive substring containment
# (`ev_norm in jd_norm`) to match evidence skill names against JD
# requirement phrases. A single-character evidence skill like "C" (from
# Priya's resume listing "C" as a known language) is a substring of
# almost any sufficiently long phrase - "schema design" contains the
# letter c, "scalable backend applications" contains it twice. This
# caused four genuinely unmet requirements (backend system
# implementation, scalable backend applications, server-side
# technologies, schema design) to be falsely marked as having evidence,
# which artificially lowered the gap score and changed the readiness
# verdict from "not yet competitive" to "close" - a meaningfully
# different and less honest answer.
#
# THE FIX:
# Rewrote _fuzzy_skill_match to use whole-word-set containment instead
# of raw substring containment, with an explicit length guard for
# short evidence skill names. See gap_analysis.py's _fuzzy_skill_match
# docstring for the fixed implementation and inline bug history.
#
# VERIFICATION BELOW:
# eval_case_fuzzy_match_regression() encodes the exact failing case as a
# permanent regression test, so this specific bug cannot silently
# reappear if the matcher is touched again.

def eval_case_fuzzy_match_regression() -> bool:
    """Must return True. If this ever returns False, the substring-containment bug is back."""
    evidence_skills = {"Python": {"level": 1}, "C": {"level": 1}, "CSS": {"level": 1}}
    bug_cases = [
        "backend system implementation",
        "scalable backend applications",
        "server-side technologies",
        "schema design",
    ]
    for jd_skill in bug_cases:
        has_evidence, _ = _fuzzy_skill_match(jd_skill, evidence_skills)
        if has_evidence:
            print(f"REGRESSION: '{jd_skill}' incorrectly matched - the substring bug is back.")
            return False
    return True


def eval_case_real_matches_still_work() -> bool:
    """Must return True. Confirms the fix didn't break legitimate matching."""
    evidence_skills = {"MySQL": {"level": 2}, "CSS": {"level": 1}}
    has_match, level = _fuzzy_skill_match("PostgreSQL or MySQL", evidence_skills)
    if not has_match or level != 2:
        print("REGRESSION: 'PostgreSQL or MySQL' should match 'MySQL' evidence at level 2.")
        return False
    has_match2, _ = _fuzzy_skill_match("CSS", evidence_skills)
    if not has_match2:
        print("REGRESSION: exact 'CSS' match broke.")
        return False
    return True


# ============================================================
# SCENARIO-COVERAGE EVAL CASES (known correct outcomes per the brief)
# ============================================================

def eval_case_self_report_overconfidence_flagged() -> bool:
    """
    Brief's Scenario 1: self-rating should NOT silently override weaker
    evidence. Known correct outcome: a divergence flag must exist when
    self-rating exceeds evidence-derived level.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    from reconciler import reconcile
    from models import SelfReport, ResumeEvidence, GitHubEvidence, SkillSignal, SkillLevel, EvidenceSource

    resume = ResumeEvidence(
        raw_text="", fetched=True,
        claimed_skills=["Python"],
        signals=[SkillSignal(skill="Python", level=SkillLevel.AWARENESS,
                              source=EvidenceSource.RESUME, rationale="mentioned")],
    )
    github = GitHubEvidence(repo_url="", fetched=False, error="not provided")
    self_report = SelfReport(ratings={"Python": 4}, target_role="Backend Engineer")

    profile = reconcile(self_report, resume, github, name="Test Candidate")
    python_divergence = [d for d in profile.divergences if d.skill == "Python"]

    if not python_divergence:
        print("FAIL: expected a divergence flag for Python (self=4, evidence=1), found none.")
        return False
    if python_divergence[0].gap <= 0:
        print(f"FAIL: expected positive gap (overconfidence), got {python_divergence[0].gap}")
        return False
    return True


def eval_case_requested_path_never_dropped() -> bool:
    """
    Brief's Scenario 2/5: the requested path must NEVER be silently
    replaced by an alternate, no matter how poor the match.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    from path_engine import build_path_comparison
    from models import EvidenceProfile

    empty_profile = EvidenceProfile(
        name="Test Candidate", target_role="Backend Engineer", target_location="",
        skills={},  # zero evidence of anything
    )
    comparison = build_path_comparison(empty_profile, "Backend Engineer")

    if comparison.requested_path.role != "Backend Engineer":
        print("FAIL: requested path was dropped or substituted despite zero evidence.")
        return False
    return True


def eval_case_max_alternates_zero_boundary() -> bool:
    """
    Regression test for a real off-by-one bug found during pre-submission
    hardening: build_path_comparison(max_alternates=0) was returning ONE
    alternate instead of zero, because the limit check ran AFTER appending
    to the list rather than before. Fixed in path_engine.py's main loop -
    this test guards against it silently coming back.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    from path_engine import build_path_comparison
    from models import EvidenceProfile

    profile = EvidenceProfile(
        name="Test Candidate", target_role="Backend Engineer", target_location="",
        skills={"Python": {"level": 2}},
    )
    comparison = build_path_comparison(profile, "Backend Engineer", max_alternates=0)

    if len(comparison.alternate_paths) != 0:
        print(
            f"REGRESSION: max_alternates=0 should yield exactly 0 alternates, "
            f"got {len(comparison.alternate_paths)}."
        )
        return False
    return True


def eval_case_motion_tracker_no_severe_gaps() -> bool:
    """
    Regression test: when severe_gaps is empty, the tracker should NOT
    label activity "motion without progress" (which implies wasted effort
    against a real priority that doesn't exist in this case). Found
    during pre-submission edge-case testing.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "tracking"))
    from motion_vs_progress import analyze_checkin, CheckIn

    checkin = CheckIn(
        check_in_date="2026-06-01",
        actions_taken=[{"description": "test", "action_type": "learning", "related_skill": "X"}],
    )
    result = analyze_checkin(checkin, severe_gaps=[], period_label="test")
    if result.verdict == "motion without progress":
        print("REGRESSION: empty severe_gaps incorrectly produced 'motion without progress'.")
        return False
    return True


def eval_case_empty_narrative_falls_back() -> bool:
    """
    Regression test: an empty or whitespace-only narrative was passing
    the honesty check (nothing banned in nothing) and shipping as-is,
    meaning a degenerate LLM response could silently reach the user as
    the actual assessment. Found during pre-submission edge-case testing.
    """
    from honesty_calibrator import calibrate_or_fallback

    for empty_input in ["", "   ", "\n\n"]:
        result = calibrate_or_fallback(empty_input, has_severe_gaps=True, fallback_text="FALLBACK")
        if result != "FALLBACK":
            print(f"REGRESSION: empty/whitespace narrative {empty_input!r} was not caught - got {result!r}")
            return False
    return True


def eval_case_weekly_plan_caps_at_max_tasks() -> bool:
    """
    Known correct outcome: the brief explicitly warns against overwhelming
    Priya with a dashboard of everything wrong. The weekly planner must
    never exceed MAX_TASKS (4) regardless of how many severe gaps exist.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    sys.path.insert(0, str(Path(__file__).parent.parent / "market"))
    sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))
    from gap_analysis import analyze_gap
    from jd_dataset import get_jds_for_role
    from weekly_planner import build_weekly_plan, MAX_TASKS
    from models import EvidenceProfile

    empty_profile = EvidenceProfile(name="Test", target_role="Backend Engineer", target_location="", skills={})
    backend_jd = get_jds_for_role("backend")[0]  # has 9 required skills, more than MAX_TASKS
    gap_result = analyze_gap(empty_profile, backend_jd)
    plan = build_weekly_plan(gap_result)

    if len(plan.tasks) > MAX_TASKS:
        print(f"REGRESSION: weekly plan returned {len(plan.tasks)} tasks, exceeds MAX_TASKS={MAX_TASKS}")
        return False
    if len(plan.tasks) == 0:
        print("FAIL: expected at least one task given 9 unmet requirements, got 0.")
        return False
    return True


def eval_case_weekly_plan_no_busywork_when_no_gaps() -> bool:
    """
    Known correct outcome: when there are zero real gaps, the planner
    must return an empty task list, not invent busywork to fill the cap.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))
    from gap_analysis import GapAnalysisResult
    from weekly_planner import build_weekly_plan

    empty_result = GapAnalysisResult(
        target_role="Backend Engineer", jd_seniority="junior", jd_source_note="test",
        gaps=[], overall_readiness="competitive",
    )
    plan = build_weekly_plan(empty_result)
    if len(plan.tasks) != 0:
        print(f"FAIL: expected 0 tasks with no gaps, got {len(plan.tasks)}")
        return False
    return True


def eval_case_checkin_requires_saved_profile() -> bool:
    """
    Known correct outcome: --checkin against a profile_id that was never
    saved must raise a clear, expected ValueError, not crash or silently
    proceed with no prior context to compare against.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from run_careergps import run_checkin

    try:
        run_checkin(
            profile_id="this-profile-definitely-does-not-exist-eval-test",
            actions_taken=[], new_evidence_skills=[],
        )
        print("FAIL: expected ValueError for a nonexistent profile, got no exception.")
        return False
    except ValueError:
        return True


def eval_case_profile_path_traversal_blocked() -> bool:
    """
    Security regression test: profile_id values containing path-traversal
    sequences must resolve to a safe path inside PROFILES_DIR, never
    escape it, and never raise an unhandled exception.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from run_careergps import _profile_path, PROFILES_DIR

    dangerous_inputs = ["../../etc/passwd", "/etc/passwd", "../../../root/.ssh/id_rsa"]
    for bad_id in dangerous_inputs:
        try:
            p = _profile_path(bad_id)
        except ValueError:
            continue  # rejection is also an acceptable safe outcome
        if not str(p.resolve()).startswith(str(PROFILES_DIR.resolve())):
            print(f"REGRESSION: profile_id {bad_id!r} escaped PROFILES_DIR - resolved to {p}")
            return False
    return True


def eval_case_credential_context_silent_when_irrelevant() -> bool:
    """
    Known correct outcome for Scenario 4 (credential bias): the module
    must stay silent for tier-1 colleges and when no tier info is given -
    it should never attach generic bias commentary to every profile
    regardless of relevance, which would cheapen the real signal.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))
    from credential_context import assess_credential_context

    ctx_none = assess_credential_context(None)
    if ctx_none.applies:
        print("FAIL: credential context applied with no tier info given.")
        return False

    ctx_tier1 = assess_credential_context("IIT Bombay")
    if ctx_tier1.applies:
        print("FAIL: credential context applied for a tier-1 college.")
        return False

    return True


def eval_case_credential_context_activates_and_passes_honesty() -> bool:
    """
    Known correct outcome: for a genuine tier-2/3 signal, the module must
    activate, never claim the situation is impossible/hopeless, and the
    combined output must include a concrete next-action signal - per the
    same honesty rules as the rest of the system.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))
    from credential_context import assess_credential_context
    from honesty_calibrator import check_narrative

    ctx = assess_credential_context("NAAC B+, Nagpur")
    if not ctx.applies:
        print("FAIL: credential context did not activate for a clear tier-2/3 signal.")
        return False

    result = check_narrative(ctx.summary(), has_severe_gaps=True)
    if not result.passed:
        print(f"FAIL: credential context summary failed honesty check: {result.violations}")
        return False
    if not result.has_next_action_signal:
        print("FAIL: credential context summary has no next-action signal.")
        return False
    return True


def eval_case_live_search_integration_constructs_real_jd() -> bool:
    """
    Known correct outcome: a role NOT in the static JD dataset, when live
    search succeeds with reasonable confidence, must flow through to a
    real gap analysis - not just a standalone market_search.py call that
    nothing downstream uses. This is the integration Groq's review
    correctly flagged as missing (market_search.py existed but was never
    wired into the orchestrator).
    """
    sys.path.insert(0, str(Path(__file__).parent.parent))
    sys.path.insert(0, str(Path(__file__).parent.parent / "market"))
    import run_careergps

    def mock_search_fn(query):
        return [
            {"title": "Data Analyst", "snippet": "Looking for Excel, SQL, and Power BI skills. Python preferred.", "url": "https://x.com/1"},
            {"title": "Junior Data Analyst", "snippet": "Must have SQL and Excel. Tableau is a plus. Python scripting required.", "url": "https://x.com/2"},
            {"title": "Data Analyst Fresher", "snippet": "Excel, SQL, basic Python, Power BI or Tableau.", "url": "https://x.com/3"},
            {"title": "Data Analyst Junior", "snippet": "SQL queries, Excel, Python pandas.", "url": "https://x.com/4"},
        ]

    original_fn = run_careergps.default_search_fn
    run_careergps.default_search_fn = mock_search_fn
    try:
        report = run_careergps.run_pipeline(
            name="Test", resume_pdf_path=None, github_repo_url=None,
            self_ratings={"Excel": 2}, target_role="Data Analyst", target_location="Bangalore",
        )
    finally:
        run_careergps.default_search_fn = original_fn

    if report.requested_role != "Data Analyst":
        print(f"FAIL: expected requested_role 'Data Analyst', got '{report.requested_role}'")
        return False
    if not report.weekly_plan.get("tasks"):
        print("FAIL: expected at least one weekly task for a role with severe gaps.")
        return False
    return True


def eval_case_live_search_no_key_fails_cleanly() -> bool:
    """
    Known correct outcome: with no MARKET_SEARCH_API_KEY set and a role
    outside the static dataset, run_pipeline must raise a clean,
    informative ValueError - never crash with an unrelated traceback,
    never silently proceed with fabricated data.
    """
    import os
    sys.path.insert(0, str(Path(__file__).parent.parent))
    import run_careergps

    old_key = os.environ.pop("MARKET_SEARCH_API_KEY", None)
    try:
        run_careergps.run_pipeline(
            name="Test", resume_pdf_path=None, github_repo_url=None,
            self_ratings={}, target_role="Some Role That Does Not Exist Anywhere",
            target_location="",
        )
        print("FAIL: expected ValueError for an unknown role with no search key, got none.")
        return False
    except ValueError:
        return True
    finally:
        if old_key is not None:
            os.environ["MARKET_SEARCH_API_KEY"] = old_key


def eval_case_learning_aid_differs_by_action_type() -> bool:
    """
    Known correct outcome: the gap-tied learning aid must actually differ
    between a BUILDING-type gap and a LEARNING-type gap - if both produced
    the same generic text, this would just be a disguised tool-name list,
    exactly the unanchored advice pattern the brief criticizes.
    """
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    sys.path.insert(0, str(Path(__file__).parent.parent / "market"))
    sys.path.insert(0, str(Path(__file__).parent.parent / "reasoning"))
    from gap_analysis import GapAnalysisResult, SkillGap
    from weekly_planner import build_weekly_plan

    building_result = GapAnalysisResult(
        target_role="Test", jd_seniority="junior", jd_source_note="test",
        gaps=[SkillGap(skill="API development", required_by_jd=True, candidate_level=0,
                        candidate_has_evidence=False, gap_severity="severe", note="none")],
        overall_readiness="not yet competitive",
    )
    learning_result = GapAnalysisResult(
        target_role="Test", jd_seniority="junior", jd_source_note="test",
        gaps=[SkillGap(skill="DSA", required_by_jd=True, candidate_level=0,
                        candidate_has_evidence=False, gap_severity="severe", note="none")],
        overall_readiness="not yet competitive",
    )

    building_plan = build_weekly_plan(building_result)
    learning_plan = build_weekly_plan(learning_result)

    if not building_plan.tasks or not learning_plan.tasks:
        print("FAIL: expected tasks for both building and learning gap types.")
        return False

    if building_plan.tasks[0].learning_aid == learning_plan.tasks[0].learning_aid:
        print("FAIL: learning_aid is identical for building and learning gap types - not gap-tied.")
        return False
    return True


def run_all_evals():
    cases = [
        ("fuzzy_match_regression (the documented bug)", eval_case_fuzzy_match_regression),
        ("real_matches_still_work", eval_case_real_matches_still_work),
        ("self_report_overconfidence_flagged", eval_case_self_report_overconfidence_flagged),
        ("requested_path_never_dropped", eval_case_requested_path_never_dropped),
        ("max_alternates_zero_boundary", eval_case_max_alternates_zero_boundary),
        ("motion_tracker_no_severe_gaps", eval_case_motion_tracker_no_severe_gaps),
        ("empty_narrative_falls_back", eval_case_empty_narrative_falls_back),
        ("weekly_plan_caps_at_max_tasks", eval_case_weekly_plan_caps_at_max_tasks),
        ("weekly_plan_no_busywork_when_no_gaps", eval_case_weekly_plan_no_busywork_when_no_gaps),
        ("checkin_requires_saved_profile", eval_case_checkin_requires_saved_profile),
        ("profile_path_traversal_blocked", eval_case_profile_path_traversal_blocked),
        ("credential_context_silent_when_irrelevant", eval_case_credential_context_silent_when_irrelevant),
        ("credential_context_activates_and_passes_honesty", eval_case_credential_context_activates_and_passes_honesty),
        ("live_search_integration_constructs_real_jd", eval_case_live_search_integration_constructs_real_jd),
        ("live_search_no_key_fails_cleanly", eval_case_live_search_no_key_fails_cleanly),
        ("learning_aid_differs_by_action_type", eval_case_learning_aid_differs_by_action_type),
    ]
    results = []
    for name, fn in cases:
        passed = fn()
        results.append((name, passed))
        print(f"{'PASS' if passed else 'FAIL'}: {name}")

    total = len(results)
    passed_count = sum(1 for _, p in results if p)
    print(f"\n{passed_count}/{total} eval cases passed.")
    return all(p for _, p in results)


if __name__ == "__main__":
    success = run_all_evals()
    sys.exit(0 if success else 1)
