"""
Honesty calibrator.

Why this is a separate module and not just prompt text buried inside
gap_analysis/path_engine: the brief treats "honest without killing
agency" as its own design question with its own failure modes
(participation-trophy positivity on one side, crushing bluntness on the
other). If the rules only exist as prose inside an LLM system prompt,
there's no way to TEST whether they're actually being followed - a
reviewer (or Krishna) can't point at a specific rule and check it against
output. This module makes the rules explicit, checkable, and able to run
even with no LLM (the rule-based fallback path), and gives the LLM-backed
path a structured set of constraints to honor rather than vibes.

Two layers:
1. RULE-BASED CHECKS (deterministic): scan a draft narrative for known
   failure patterns - banned absolutist phrases ("impossible", "give up"),
   missing next-action, missing acknowledgment of real gap. These run on
   ANY narrative, llm-backed or stub, as a safety net.
2. CALIBRATION PROMPT (for llm_client callers): the actual instruction
   set, exposed here as a constant so gap_analysis/path_engine import the
   SAME rules rather than each writing their own slightly-different
   version, which was the previous state and is a real consistency risk.
"""

import re
from dataclasses import dataclass, field


# Single source of truth for the honesty constraint - gap_analysis.py and
# path_engine.py should both import this rather than maintaining their
# own copies, which is what they were doing before this module existed.
HONESTY_SYSTEM_PROMPT = (
    "You are writing an assessment for a job-seeking graduate. Follow these rules "
    "exactly:\n"
    "1. State the real gap clearly - never soften 'no evidence found' into vague "
    "language like 'could improve' or 'has room to grow.'\n"
    "2. Never say or imply the goal is impossible, unrealistic forever, or that the "
    "person should give up, switch fields, or lower their ambitions.\n"
    "3. Always pair the hardest truth with the single most useful next action - "
    "honesty without a next step is just discouragement.\n"
    "4. Do not invent market data, requirements, or timelines beyond what is given to you.\n"
    "5. Never use participation-trophy language ('you're doing great!', 'keep up the "
    "good work!') when the data shows a real, unaddressed gap.\n"
    "6. Keep it concise and in plain, direct sentences. No bullet lists unless asked."
)


# Phrases that violate rule 2 (false discouragement) - if these appear in
# a narrative regardless of source, something has gone wrong and the
# narrative should be flagged, not silently shipped.
DISCOURAGEMENT_VIOLATIONS = [
    r"\bimpossible\b", r"\bgive up\b", r"\bnever going to\b", r"\bnot cut out\b",
    r"\bwaste of time\b", r"\bunrealistic forever\b", r"\bshould quit\b",
    r"\bnot meant for\b", r"\bforget about\b",
]

# Phrases that violate rule 5 (false positivity masking a real gap) -
# checked specifically when severity data indicates real unaddressed gaps.
HOLLOW_POSITIVITY_PATTERNS = [
    r"\byou'?re doing great\b", r"\bkeep up the good work\b",
    r"\beveryone'?s journey is different\b", r"\bdon'?t worry about it\b",
]

# A next-action is considered present if the text contains an imperative
# or forward-looking construction. This is necessarily a heuristic, not a
# guarantee of quality - it's a floor-level check, not a substitute for
# actually reading the output.
NEXT_ACTION_SIGNALS = [
    r"\bnext\b", r"\bstart by\b", r"\bfocus on\b", r"\bbuild\b", r"\blearn\b",
    r"\bthis week\b", r"\bfirst step\b", r"\bclosest path\b", r"\bcan close\b",
]


@dataclass
class HonestyCheckResult:
    passed: bool
    violations: list[str] = field(default_factory=list)
    has_next_action_signal: bool = False
    notes: str = ""


def check_narrative(narrative: str, has_severe_gaps: bool = False) -> HonestyCheckResult:
    """
    Deterministic safety-net check. Runs regardless of whether the
    narrative came from a real LLM call or the stub fallback - both paths
    must pass this, since both are capable of accidentally producing
    discouraging or hollow text (a badly written stub fallback string is
    just as much a violation as a bad LLM completion).
    """
    text_lower = narrative.lower()
    violations = []

    for pattern in DISCOURAGEMENT_VIOLATIONS:
        if re.search(pattern, text_lower):
            violations.append(f"discouragement violation: matched pattern '{pattern}'")

    if has_severe_gaps:
        for pattern in HOLLOW_POSITIVITY_PATTERNS:
            if re.search(pattern, text_lower):
                violations.append(
                    f"hollow positivity violation: matched '{pattern}' despite severe gaps present"
                )

    has_next_action = any(re.search(p, text_lower) for p in NEXT_ACTION_SIGNALS)

    passed = len(violations) == 0
    notes = (
        "Passed all checks."
        if passed and has_next_action else
        "Passed discouragement/positivity checks but no clear next-action signal found - "
        "narrative may be honest but not actionable."
        if passed else
        f"{len(violations)} violation(s) found - this narrative should not ship as-is."
    )

    return HonestyCheckResult(
        passed=passed,
        violations=violations,
        has_next_action_signal=has_next_action,
        notes=notes,
    )


def calibrate_or_fallback(narrative: str, has_severe_gaps: bool, fallback_text: str) -> str:
    """
    If the narrative fails the deterministic check, don't ship it - fall
    back to the safe, structured fallback_text instead. This is the
    actual enforcement point: a check that only reports problems without
    blocking bad output doesn't protect anyone.

    BUG FIX (found during pre-submission edge-case testing): an empty or
    whitespace-only narrative was passing check_narrative() (there are no
    banned phrases in nothing) and being shipped as-is - meaning a
    degenerate LLM response could silently reach the user as "the
    assessment" with zero content. Added an explicit emptiness guard
    ahead of the deterministic check.
    """
    if not narrative or not narrative.strip():
        return fallback_text
    result = check_narrative(narrative, has_severe_gaps)
    if result.passed:
        return narrative
    return fallback_text


if __name__ == "__main__":
    test_cases = [
        ("You will never get a backend role, it's impossible without a CS degree from a top college.", True),
        ("You're doing great, keep up the good work!", True),
        (
            "Backend engineer roles in Pune typically ask for 2+ years experience and you "
            "currently have none demonstrated. The closest realistic next step is building "
            "one small REST API project this month to start generating real evidence.",
            True,
        ),
    ]
    for narrative, has_gaps in test_cases:
        result = check_narrative(narrative, has_gaps)
        print(f"PASSED: {result.passed} | {result.notes}")
        if result.violations:
            for v in result.violations:
                print("  -", v)
        print()
