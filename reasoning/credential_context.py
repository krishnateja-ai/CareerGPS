"""
Credential context module.

Direct answer to the brief's Scenario 4: two candidates with identical
skill profiles, one from IIT Bombay, one from a non-tier-1 college, get
different callback rates. The brief asks pointedly: "Should it pretend
the bias does not exist, or factor it into its recommendations?"

The answer this module encodes: NEITHER pretend it doesn't exist NOR
treat it as a fixed, unbeatable wall. Both are dishonest in different
ways - the first denies Priya's lived experience, the second tells her
effort doesn't matter (which the brief explicitly warns against:
"never imply the goal is impossible"). The grounded middle: name the
real market pattern factually, then convert it into the SAME currency
the rest of this system already uses - concrete, verifiable signal-
amplification actions - so the response to "this is unfair" is "here is
what measurably compensates for it," not a shrug or a platitude.

Every claim here is sourced from real search results about Indian tech
hiring patterns (see CREDENTIAL_CONTEXT_SOURCE_NOTE), not generated from
assumption - same evidentiary bar as jd_dataset.py and market_search.py.

Design constraint: this module NEVER lowers a gap score, NEVER changes
a readiness verdict, and NEVER appears unless college tier information
is actually provided. Acknowledging bias is informational context
alongside the gap analysis, not a second scoring system - conflating the
two would mean the system is guessing at how much bias to "correct for,"
which is exactly the kind of fabricated precision the brief warns against
elsewhere (market data must be traceable, not invented).
"""

from dataclasses import dataclass, field

CREDENTIAL_CONTEXT_SOURCE_NOTE = (
    "Grounded in real reporting on Indian tech hiring patterns (CCBP blog, "
    "KodNest tier-3 success-story writeups, NLB Services 2025-2026 hiring "
    "analysis), via live search 2026-06-20. Tier-1 institutions (IITs, NITs, "
    "BITS) receive preferential access to campus recruiting pipelines at "
    "large/brand-name companies. Growth-stage startups and SaaS companies "
    "more often hire off-campus on demonstrated skill (GitHub, hackathons, "
    "coding-challenge platforms) rather than college brand."
)

# Concrete, sourced signal-amplification actions - these are the same
# "verifiable task" shape as weekly_planner.py's tasks, deliberately, so
# this integrates into the same mental model rather than introducing a
# new kind of advice.
SIGNAL_AMPLIFICATION_ACTIONS = [
    "Build and ship 2-3 real projects with clean READMEs on GitHub - for "
    "off-campus and startup hiring, a working project is frequently weighted "
    "more heavily than college name.",
    "Participate in public coding challenges (HackerRank, HackerEarth, "
    "competitive programming contests) - these create a skill signal that "
    "exists independently of where you studied.",
    "Target growth-stage startups and SaaS companies specifically for "
    "early applications - reporting consistently shows these segments hire "
    "off-campus on skill more than large brand-name companies do.",
    "Apply directly (off-campus) rather than relying only on a college "
    "placement cell - many opportunities for non-tier-1 candidates come "
    "through direct applications and referrals, not campus pipelines.",
]


@dataclass
class CredentialContext:
    college_tier_provided: bool
    applies: bool  # only True if there's something meaningful to say
    factual_note: str = ""
    amplification_actions: list[str] = field(default_factory=list)
    source_note: str = ""

    def summary(self) -> str:
        if not self.applies:
            return ""
        lines = [self.factual_note, ""]
        lines.append("What measurably helps candidates in this situation:")
        for a in self.amplification_actions:
            lines.append(f"- {a}")
        return "\n".join(lines)


def assess_credential_context(college_tier: str | None, target_companies_hint: str | None = None) -> CredentialContext:
    """
    college_tier: free-text, e.g. "tier-1", "tier-2", "tier-3", "NAAC B+",
    or None if not provided. This module does NOTHING if tier info isn't
    given - it never guesses or infers a tier from a college name, since
    that would be exactly the kind of fabricated-precision the rest of
    this system explicitly avoids (see market data grounding rules).
    """
    if not college_tier or not college_tier.strip():
        return CredentialContext(college_tier_provided=False, applies=False)

    tier_lower = college_tier.lower()
    is_lower_tier_signal = any(
        marker in tier_lower for marker in ["tier-2", "tier-3", "tier 2", "tier 3", "naac b", "non-tier", "non tier"]
    )

    if not is_lower_tier_signal:
        # Tier-1 or unrecognized/ambiguous input - nothing material to add.
        # Being silent here is deliberate: this module only activates when
        # there's a real, sourced pattern to name, not a generic disclaimer
        # attached to every profile regardless of relevance.
        return CredentialContext(college_tier_provided=True, applies=False)

    factual_note = (
        "A real pattern worth naming plainly: candidates from tier-2/tier-3 "
        "colleges in India report lower callback rates at large, brand-name "
        "companies that rely heavily on campus recruiting pipelines "
        "weighted toward tier-1 institutions. This is a real market "
        "pattern, not a reflection of your actual capability, and it is "
        "not a fixed wall - reporting on candidates from similar starting "
        "points consistently shows it can be measurably offset, not by "
        "waiting for the bias to disappear, but by changing which "
        "channel and which kind of company you target."
    )

    return CredentialContext(
        college_tier_provided=True,
        applies=True,
        factual_note=factual_note,
        amplification_actions=list(SIGNAL_AMPLIFICATION_ACTIONS),
        source_note=CREDENTIAL_CONTEXT_SOURCE_NOTE,
    )


if __name__ == "__main__":
    print("=== Tier-3 college (should apply) ===")
    ctx = assess_credential_context("NAAC B+, Nagpur")
    print(ctx.summary())
    print()
    print("=== Tier-1 college (should NOT apply) ===")
    ctx2 = assess_credential_context("IIT Bombay")
    print("applies:", ctx2.applies)
    print()
    print("=== No tier info given (should NOT apply) ===")
    ctx3 = assess_credential_context(None)
    print("applies:", ctx3.applies)
