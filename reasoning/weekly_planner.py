"""
Weekly action planner.

Direct gap this module closes: the brief says, almost verbatim, that
Priya doesn't need a dashboard - she needs "here is what to do this
week." Before this module existed, the pipeline produced a readiness
verdict and a narrative, but never converted that into a small number of
concrete, checkable tasks. A narrative that says "you have a gap in API
development" is still just information; "build a small REST API with
2 endpoints and push it with a README this week" is a task Priya can
actually start and finish.

Design constraints, each one a direct answer to a brief requirement:

1. CAP AT 2-4 TASKS, ALWAYS. The brief explicitly warns against
   overwhelming Priya. This module hard-caps output regardless of how
   many severe gaps exist - prioritizing the most severe, building-type
   gaps first, since those are the ones that need real new evidence
   (not just more reading) to move the needle.

2. EVERY TASK MUST BE VERIFIABLE. A task without a concrete "how you'll
   know it's done" is a suggestion, not a plan - and isn't checkable by
   the motion-vs-progress tracker either. Each task gets a verification
   string that doubles as what a future check-in would look for as
   "new evidence" (closing the loop with tracking/motion_vs_progress.py).

3. REUSES GAP_TO_ACTION_TYPE FROM motion_vs_progress.py RATHER THAN
   REDEFINING IT. The same gap->action-type mapping has to be used in
   both places, or the weekly plan could recommend a "building" task for
   a gap the tracker later expects "learning" evidence for - a
   consistency bug that would be invisible until someone actually ran
   a check-in. Importing the shared mapping makes this structurally
   impossible rather than relying on two files staying in sync by hand.

4. NO LLM CALL FOR TASK SELECTION, ONLY FOR PHRASING. Which gaps become
   tasks is deterministic (severity + action type), same principle as
   gap_analysis.py - judgment calls go through the LLM, lookups don't.
   The LLM pass (optional, stub-safe) only rewrites the task description
   into more natural language; the underlying gap/action-type/
   verification triple is always present even in stub mode.
"""

import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
sys.path.insert(0, str(Path(__file__).parent.parent / "tracking"))

from gap_analysis import GapAnalysisResult, SkillGap
from motion_vs_progress import GAP_TO_ACTION_TYPE, DEFAULT_ACTION_TYPE, ActionType
from llm_client import complete
from honesty_calibrator import HONESTY_SYSTEM_PROMPT, calibrate_or_fallback

MAX_TASKS = 4
MIN_TASKS = 2

# Verification templates per action type - these are deliberately concrete
# and checkable, not vague ("get better at X"). Each one is also written
# so it doubles as a real "new evidence" signal motion_vs_progress.py
# could detect on a future check-in (a pushed repo, a logged application).
VERIFICATION_TEMPLATE = {
    ActionType.BUILDING: (
        "Push working code to a public GitHub repo with a README describing what it does. "
        "This becomes new GitHub evidence the system can detect on your next check-in."
    ),
    ActionType.LEARNING: (
        "Be able to explain the concept out loud, unscripted, in under 2 minutes - "
        "and write down 2 things you learned that you didn't already know."
    ),
    ActionType.APPLYING: (
        "Submit the application and log it (role, company, date) so it can be tracked "
        "across check-ins."
    ),
}

# Short, concrete task templates per skill - covers the skills most likely
# to appear as severe gaps in our current JD dataset. Falls back to a
# generic but still concrete template for anything not explicitly listed,
# so this never silently produces a vague task for an unmapped skill.
TASK_TEMPLATE = {
    "API development": "Build a small REST API with at least 2 endpoints (e.g. using FastAPI or Flask).",
    "RESTful API design": "Design and implement 2 REST endpoints following standard conventions (proper HTTP verbs, status codes).",
    "backend system implementation": "Build one small end-to-end backend feature: an endpoint that reads/writes to a real database.",
    "database management": "Build a small project that creates a database schema and performs CRUD operations against it.",
    "scalable backend applications": "Add basic error handling and input validation to an existing or new small backend project.",
    "server-side technologies": "Deploy one small backend project to a free hosting tier (Render, Railway, PythonAnywhere) so it's live and testable.",
    "schema design": "Design a database schema (3-4 tables, with relationships) for a small idea and implement it.",
    "query optimization": "Take an existing query in one of your projects and add an index; measure and note the before/after.",
    "Selenium": "Write 3 automated Selenium test cases for a public website's login or search flow.",
    "API testing knowledge": "Use Postman or pytest to write and run 5 API test cases against a public test API.",
    "System Design": "Read one system-design case study and sketch the architecture from memory afterward.",
    "DSA": "Solve 5 problems on arrays/strings on a platform like LeetCode, focusing on writing tests for your own solutions.",
}

# Learning-aid suggestions, keyed by ACTION TYPE rather than skill, because
# "how to ramp up fast" differs by the kind of gap, not the specific
# skill name - a building-type gap needs a different learning approach
# (debugging help, code review) than a learning-type gap (concept
# explanation, spaced repetition). Each entry names a specific prompt or
# usage pattern, not just a tool name - "use Claude" is the kind of
# unanchored advice this whole system exists to avoid; "paste your error
# message and ask Claude to explain root cause, not just the fix" is
# specific enough to actually act on.
#
# This is intentionally NOT a general AI-tool directory. It only ever
# appears attached to a specific task for a specific gap, the same way
# weekly_planner's verification steps do - never as a standalone "here
# are some tools" list, which would be exactly the generic, unanchored
# advice the brief's "What Exists Today" section criticizes.
LEARNING_AID_TEMPLATE = {
    ActionType.BUILDING: (
        "While building: paste error messages into Claude or ChatGPT and ask for the "
        "root cause, not just the fix - you retain more from understanding why it broke "
        "than from a working patch. After it runs, ask the same tool to review your code "
        "for one thing to improve (structure, error handling, or naming) - small, specific "
        "feedback loops beat a long tutorial."
    ),
    ActionType.LEARNING: (
        "Before practicing: ask Claude or NotebookLM to generate a short mind-map or "
        "structured summary of the concept from 1-2 sources you trust, then explain it "
        "back in your own words - the explain-back step is what makes it stick, not the "
        "summary itself. If you prefer audio, NotebookLM's audio-overview feature works "
        "well for review during a commute, but pair it with writing 2 takeaways afterward "
        "so it's not passive listening."
    ),
    ActionType.APPLYING: (
        "Before applying: ask Claude to review your resume bullet points against the "
        "specific job description and flag where your evidence doesn't match the listed "
        "requirements - this catches gaps before a recruiter does, not after."
    ),
}


@dataclass
class WeeklyTask:
    skill_gap: str
    action_type: str
    task: str
    verification: str
    why: str  # ties back to the specific gap severity, kept short
    learning_aid: str  # gap-tied, specific suggestion for how to ramp up fast - never a generic tool list

    def to_json(self):
        return asdict(self)


@dataclass
class WeeklyPlan:
    target_role: str
    tasks: list[WeeklyTask] = field(default_factory=list)
    skipped_gap_count: int = 0  # severe gaps that exist but didn't make the cut, per the cap
    llm_backed_phrasing: bool = False

    def to_json(self):
        import json
        return json.dumps(asdict(self), indent=2, default=str)

    def summary(self) -> str:
        lines = [f"=== This week, for {self.target_role} ==="]
        for i, t in enumerate(self.tasks, 1):
            lines.append(f"{i}. {t.task}")
            lines.append(f"   Why: {t.why}")
            lines.append(f"   Verify: {t.verification}")
            lines.append(f"   Learn faster: {t.learning_aid}")
        if self.skipped_gap_count > 0:
            lines.append(
                f"\n({self.skipped_gap_count} more gap(s) exist but are intentionally left "
                f"off this week's list - the brief is explicit that Priya doesn't need a "
                f"dashboard of everything wrong, she needs a short, doable list.)"
            )
        return "\n".join(lines)


def _gap_priority_key(gap: SkillGap) -> tuple:
    """
    Severe gaps first, then moderate. Within the same severity, BUILDING
    gaps are prioritized over LEARNING/APPLYING - per the brief's
    Scenario 3, building-type evidence is what actually moves a gap
    score, and is the thing most likely to be skipped in favor of "easier"
    learning tasks. This ordering directly counters that failure mode
    rather than being neutral about it.
    """
    severity_rank = {"severe": 0, "moderate": 1, "minor": 2, "none": 3}
    action_type = GAP_TO_ACTION_TYPE.get(gap.skill, DEFAULT_ACTION_TYPE)
    action_rank = {ActionType.BUILDING: 0, ActionType.APPLYING: 1, ActionType.LEARNING: 2}
    return (severity_rank.get(gap.gap_severity, 3), action_rank.get(action_type, 3))


def _task_for_gap(gap: SkillGap) -> WeeklyTask:
    action_type = GAP_TO_ACTION_TYPE.get(gap.skill, DEFAULT_ACTION_TYPE)
    task_text = TASK_TEMPLATE.get(
        gap.skill,
        f"Find one small, concrete way to practice '{gap.skill}' this week and produce "
        f"something checkable (code, a written explanation, or a logged application).",
    )
    verification = VERIFICATION_TEMPLATE[action_type]
    learning_aid = LEARNING_AID_TEMPLATE[action_type]
    why = (
        f"'{gap.skill}' is a {gap.gap_severity} gap for this role with zero/weak current "
        f"evidence - {gap.note}"
    )
    return WeeklyTask(
        skill_gap=gap.skill,
        action_type=action_type.value,
        task=task_text,
        verification=verification,
        why=why,
        learning_aid=learning_aid,
    )


def build_weekly_plan(gap_result: GapAnalysisResult) -> WeeklyPlan:
    """
    Deterministic core: select and order tasks from real gap data. Always
    returns between 0 and MAX_TASKS tasks - 0 only if there are truly no
    gaps (a fully "competitive" readiness with nothing to fix), which is
    itself an honest and valid output, not an error.
    """
    real_gaps = [g for g in gap_result.gaps if g.gap_severity in ("severe", "moderate")]
    ordered = sorted(real_gaps, key=_gap_priority_key)

    selected = ordered[:MAX_TASKS]
    # Don't pad below MIN_TASKS artificially if there simply aren't enough
    # real gaps - a shorter, honest list beats inventing busywork tasks.
    skipped = max(0, len(ordered) - len(selected))

    tasks = [_task_for_gap(g) for g in selected]

    plan = WeeklyPlan(target_role=gap_result.target_role, tasks=tasks, skipped_gap_count=skipped)
    _polish_phrasing(plan)
    return plan


def _polish_phrasing(plan: WeeklyPlan) -> None:
    """
    Optional LLM pass that only rewrites task phrasing for tone/flow -
    never changes which gaps were selected or what the verification
    criteria are. If this fails or runs in stub mode, the deterministic
    task text from TASK_TEMPLATE is used as-is, which is already concrete
    and usable on its own - this pass is a polish layer, not a dependency.
    """
    if not plan.tasks:
        return

    task_list_text = "\n".join(
        f"- Gap: {t.skill_gap} | Current task text: {t.task}" for t in plan.tasks
    )
    user_prompt = (
        f"Target role: {plan.target_role}\n"
        f"Here are {len(plan.tasks)} tasks already selected for this week, with their "
        f"current phrasing:\n{task_list_text}\n\n"
        "Rewrite ONLY the task phrasing to sound natural and motivating, one per line, "
        "in the same order, prefixed with the gap name in brackets like '[gap name] task text'. "
        "Do not add tasks, remove tasks, or change what each task is actually asking for - "
        "only improve the wording. Maximum 20 words per task."
    )
    response = complete(HONESTY_SYSTEM_PROMPT, user_prompt, max_tokens=300)
    plan.llm_backed_phrasing = response.llm_backed

    if not response.llm_backed:
        return  # deterministic phrasing already in place, nothing to do

    # Parse "[gap name] text" lines and only apply if every gap is
    # accounted for - partial/malformed LLM output should not silently
    # drop or scramble tasks.
    lines = [l.strip() for l in response.text.strip().split("\n") if l.strip()]
    rewritten = {}
    for line in lines:
        if line.startswith("[") and "]" in line:
            gap_name, _, text = line[1:].partition("]")
            rewritten[gap_name.strip()] = text.strip()

    if all(t.skill_gap in rewritten for t in plan.tasks):
        for t in plan.tasks:
            candidate_text = rewritten[t.skill_gap]
            # Still run through the honesty check before accepting -
            # phrasing polish could in principle introduce discouraging
            # language even though it's a narrow rewrite task.
            t.task = calibrate_or_fallback(candidate_text, has_severe_gaps=True, fallback_text=t.task)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
    sys.path.insert(0, str(Path(__file__).parent.parent / "market"))
    from gap_analysis import analyze_gap
    from jd_dataset import get_jds_for_role
    from models import EvidenceProfile

    test_profile = EvidenceProfile(
        name="Priya Deshmukh", target_role="Backend Engineer", target_location="Pune",
        skills={
            "Python": {"level": 1, "source_used": "resume"},
            "MySQL": {"level": 1, "source_used": "resume"},
        },
    )
    backend_jd = get_jds_for_role("backend")[0]
    gap_result = analyze_gap(test_profile, backend_jd)
    plan = build_weekly_plan(gap_result)
    print(plan.summary())
