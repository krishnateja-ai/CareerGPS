"""
Motion vs. progress tracker.

Direct implementation of the brief's Scenario 3: "She completed the DSA
module. But she skipped the project-building component... compliance is
not progress." The core design move: every gap identified in gap_analysis
gets tagged with the ACTION TYPE that would close it (learning, building,
or applying). A check-in records what the candidate actually DID. The
tracker then checks whether completed actions map to the highest-priority
(most severe) open gaps - not just whether activity happened.

This requires at least two check-ins to show the pattern meaningfully
(one snapshot can't show "motion without progress" - that's inherently
a comparison across time), which is why this module's main test/demo
function simulates two check-ins explicitly.
"""

from dataclasses import dataclass, field, asdict
from datetime import date
from enum import Enum


class ActionType(str, Enum):
    LEARNING = "learning"     # courses, tutorials, reading
    BUILDING = "building"     # projects, code written, things shipped
    APPLYING = "applying"     # job applications, interviews


# Maps a skill gap to the action type most likely to actually close it.
# This is necessarily a simplification - real skill-building often needs
# all three - but the mapping exists to catch the brief's specific
# failure mode: completing LEARNING tasks while a gap that needs BUILDING
# evidence sits untouched. "Database management" as a severe gap is not
# closed by watching a course; it's closed by building something with a
# database and having that show up as new GitHub evidence.
GAP_TO_ACTION_TYPE = {
    "API development": ActionType.BUILDING,
    "backend system implementation": ActionType.BUILDING,
    "database management": ActionType.BUILDING,
    "scalable backend applications": ActionType.BUILDING,
    "server-side technologies": ActionType.BUILDING,
    "RESTful API design": ActionType.BUILDING,
    "schema design": ActionType.BUILDING,
    "query optimization": ActionType.BUILDING,
    "PostgreSQL or MySQL": ActionType.BUILDING,
    "Selenium": ActionType.BUILDING,
    "API testing knowledge": ActionType.BUILDING,
    "System Design": ActionType.LEARNING,
    "DSA": ActionType.LEARNING,
    "Data Structures": ActionType.LEARNING,
    "Algorithms": ActionType.LEARNING,
}
DEFAULT_ACTION_TYPE = ActionType.LEARNING  # conservative default for unmapped skills


@dataclass
class CheckIn:
    check_in_date: str  # ISO date string
    actions_taken: list[dict] = field(default_factory=list)  # [{"description":..., "action_type":..., "related_skill":...}]
    new_evidence_skills: list[str] = field(default_factory=list)  # skills with NEW evidence since last check-in (e.g. new github commits)


@dataclass
class MotionVsProgressResult:
    period_label: str
    actions_logged: int
    actions_by_type: dict = field(default_factory=dict)  # {"learning": 3, "building": 0, "applying": 1}
    top_priority_gap: str = ""
    top_priority_gap_action_type_needed: str = ""
    addressed_top_priority: bool = False
    new_evidence_for_top_gaps: list[str] = field(default_factory=list)
    verdict: str = ""  # "progress" | "motion without progress" | "no activity" | "partial progress"
    explanation: str = ""

    def to_json(self):
        import json
        return json.dumps(asdict(self), indent=2, default=str)


def analyze_checkin(
    check_in: CheckIn,
    severe_gaps: list[str],
    period_label: str = "this period",
) -> MotionVsProgressResult:
    """
    Compares what was DONE against what the gap analysis says is most
    urgent. This is the deterministic heart of the module - no LLM call
    needed, since "did the action's related_skill match a severe gap" is
    a lookup, not a judgment call.
    """
    actions_by_type = {"learning": 0, "building": 0, "applying": 0}
    for action in check_in.actions_taken:
        atype = action.get("action_type", "learning")
        actions_by_type[atype] = actions_by_type.get(atype, 0) + 1

    if not severe_gaps:
        top_gap = ""
        needed_type = ""
    else:
        top_gap = severe_gaps[0]  # gap_analysis already orders by discovery; first severe gap is highest-priority in this simplified model
        needed_type = GAP_TO_ACTION_TYPE.get(top_gap, DEFAULT_ACTION_TYPE).value

    addressed_top = any(
        action.get("related_skill") == top_gap and action.get("action_type") == needed_type
        for action in check_in.actions_taken
    )

    new_evidence_for_top = [s for s in check_in.new_evidence_skills if s in severe_gaps]

    total_actions = len(check_in.actions_taken)

    if total_actions == 0:
        verdict = "no activity"
        explanation = f"No actions logged for {period_label}. No new evidence either."
    elif not top_gap:
        # No severe gaps were passed in at all - there is nothing urgent
        # to measure activity against, so labeling this "motion without
        # progress" would be misleading (it implies wasted effort against
        # a known priority that doesn't exist here). Caught during
        # pre-submission edge-case testing: an earlier version fell
        # through to the generic "motion without progress" branch even
        # when severe_gaps was empty, which is a meaningfully different
        # and less honest situation than actually missing the priority gap.
        verdict = "no severe gaps tracked"
        explanation = (
            f"{total_actions} action(s) logged, but no severe gaps were provided to measure "
            f"against for {period_label}. This check-in can't say whether activity targeted "
            f"the right priority because no priority gap was given."
        )
    elif new_evidence_for_top:
        verdict = "progress"
        explanation = (
            f"New evidence found for previously severe gap(s): {', '.join(new_evidence_for_top)}. "
            f"This is real, not just activity - the evidence layer would now show a different "
            f"(better) score for these skills."
        )
    elif addressed_top:
        verdict = "partial progress"
        explanation = (
            f"Logged a {needed_type} action directly targeting the top-priority gap "
            f"('{top_gap}'), but no new evidence has shown up yet - this is the right kind "
            f"of motion, results just haven't landed."
        )
    elif actions_by_type.get("learning", 0) > 0 and needed_type == "building" and top_gap:
        verdict = "motion without progress"
        explanation = (
            f"{actions_by_type['learning']} learning action(s) logged, but the top-priority "
            f"gap ('{top_gap}') needs {needed_type}-type evidence (a real project, real code) "
            f"to actually close - not more learning. This is exactly the pattern the system "
            f"needs to flag: activity happened, but not on the thing that matters most right now."
        )
    else:
        verdict = "motion without progress"
        explanation = (
            f"{total_actions} action(s) logged, none mapped to the top-priority gap "
            f"('{top_gap}', needs {needed_type}). Activity without targeting the biggest gap."
        )

    return MotionVsProgressResult(
        period_label=period_label,
        actions_logged=total_actions,
        actions_by_type=actions_by_type,
        top_priority_gap=top_gap,
        top_priority_gap_action_type_needed=needed_type,
        addressed_top_priority=addressed_top,
        new_evidence_for_top_gaps=new_evidence_for_top,
        verdict=verdict,
        explanation=explanation,
    )


if __name__ == "__main__":
    # Simulates exactly the brief's Scenario 3: candidate does the DSA
    # (learning) module, skips project-building, across two check-ins.
    severe_gaps = ["database management", "API development", "schema design"]

    checkin_1 = CheckIn(
        check_in_date="2026-06-01",
        actions_taken=[
            {"description": "Completed DSA module on arrays and linked lists",
             "action_type": "learning", "related_skill": "DSA"},
            {"description": "Watched 3 YouTube videos on system design basics",
             "action_type": "learning", "related_skill": "System Design"},
        ],
        new_evidence_skills=[],
    )

    checkin_2 = CheckIn(
        check_in_date="2026-06-15",
        actions_taken=[
            {"description": "Completed DSA module on trees and graphs",
             "action_type": "learning", "related_skill": "DSA"},
            {"description": "Applied to 12 more backend roles",
             "action_type": "applying", "related_skill": None},
        ],
        new_evidence_skills=[],
    )

    print("=== CHECK-IN 1 (June 1) ===")
    result1 = analyze_checkin(checkin_1, severe_gaps, period_label="June 1-14")
    print(result1.to_json())
    print()
    print("=== CHECK-IN 2 (June 15) ===")
    result2 = analyze_checkin(checkin_2, severe_gaps, period_label="June 15-28")
    print(result2.to_json())
    print()
    print("=== TREND ===")
    print(f"Period 1 verdict: {result1.verdict}")
    print(f"Period 2 verdict: {result2.verdict}")
    if result1.verdict == "motion without progress" and result2.verdict == "motion without progress":
        print(
            "Two consecutive periods of motion-without-progress on the same top gap - "
            "this is the signal the system should surface explicitly to the candidate, "
            "not just log silently."
        )
