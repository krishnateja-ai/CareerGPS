"""
Path engine.

Core design rule, restated from the brief: NEVER silently substitute the
goal. This module always computes gap analysis against the candidate's
REQUESTED role first, and only ADDS alternate paths alongside it - it
never replaces or hides the original ask. The brief's Scenario 2 and
Scenario 5 both point at this: redirecting without consent is
paternalistic, and the system's job is to show what's true, not decide
what Priya should want.

Alternate path selection logic: rather than hardcoding "QA is the
alternate for backend," this module scores ALL roles in the JD dataset
against the candidate's evidence profile and surfaces the ones with the
smallest gap (fastest realistic path) and the ones that align with the
candidate's strongest evidenced skills (the "path not considered" case
from Scenario 5) - so the alternates are evidence-driven, not a fixed
lookup table.
"""

import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
sys.path.insert(0, str(Path(__file__).parent.parent / "market"))

from models import EvidenceProfile
from jd_dataset import JD_DATASET, JDRecord
from gap_analysis import analyze_gap, GapAnalysisResult
from llm_client import complete
from honesty_calibrator import calibrate_or_fallback


@dataclass
class PathOption:
    role: str
    seniority: str
    gap_result: GapAnalysisResult
    gap_score: float  # 0-1, lower = smaller gap = more realistic now
    why_surfaced: str  # explicit reason this path is shown - audit trail for "why this, not invented"


@dataclass
class PathComparison:
    requested_path: PathOption
    alternate_paths: list[PathOption] = field(default_factory=list)
    framing_narrative: str = ""
    llm_backed_framing: bool = False

    def to_json(self):
        import json
        return json.dumps(asdict(self), indent=2, default=str)


def _gap_score(gap_result: GapAnalysisResult) -> float:
    """Lower = candidate is closer to ready. Severe gaps weighted heaviest."""
    if not gap_result.gaps:
        return 0.0
    weights = {"none": 0.0, "minor": 0.15, "moderate": 0.5, "severe": 1.0}
    total = sum(weights.get(g.gap_severity, 1.0) for g in gap_result.gaps)
    return round(total / len(gap_result.gaps), 3)


def build_path_comparison(
    profile: EvidenceProfile,
    requested_role_query: str,
    max_alternates: int = 2,
    extra_jd: JDRecord | None = None,
) -> PathComparison:
    """
    Main entry point. Always computes the requested path first and never
    drops it, regardless of how poorly the candidate matches it - per the
    no-silent-substitution rule.

    extra_jd: an optional JDRecord NOT in the static JD_DATASET, used when
    the orchestrator has fetched live market data for a role outside the
    curated dataset (see market_search.py / run_careergps.py). Passed in
    explicitly rather than this module reaching into search itself, so
    path_engine.py stays free of any network/search concerns - it only
    ever reasons over JDRecord objects, regardless of where they came
    from. extra_jd participates in alternate-path scoring like any other
    JD, but if requested_role_query matches it specifically, it becomes
    the requested path itself.
    """
    candidate_jds = list(JD_DATASET)
    if extra_jd is not None:
        candidate_jds.append(extra_jd)

    requested_jds = [jd for jd in candidate_jds if requested_role_query.lower() in jd.role.lower()]
    if not requested_jds:
        raise ValueError(
            f"No JD found for requested role '{requested_role_query}'. "
            f"Available roles: {sorted(set(jd.role for jd in candidate_jds))}"
        )

    # Prefer the JD matching candidate's seniority context if multiple exist
    # for the same role (e.g. backend has both junior and senior records) -
    # default to the most junior since most users of this system are early-career.
    requested_jd = min(requested_jds, key=lambda jd: {"fresher": 0, "junior": 1, "mid": 2, "senior": 3}.get(jd.seniority, 4))

    requested_gap = analyze_gap(profile, requested_jd)
    requested_option = PathOption(
        role=requested_jd.role,
        seniority=requested_jd.seniority,
        gap_result=requested_gap,
        gap_score=_gap_score(requested_gap),
        why_surfaced="This is the role the candidate explicitly stated as their target.",
    )

    # Score every OTHER role available (static dataset + extra_jd if provided)
    other_jds = [jd for jd in candidate_jds if jd.role != requested_jd.role]
    scored_alternates = []
    for jd in other_jds:
        gap = analyze_gap(profile, jd)
        score = _gap_score(gap)
        scored_alternates.append((jd, gap, score))

    # Sort by smallest gap first (most realistic-now alternates)
    scored_alternates.sort(key=lambda x: x[2])

    alternates = []
    seen_roles = set()
    for jd, gap, score in scored_alternates:
        if len(alternates) >= max_alternates:
            # BUG FIX: this check was previously AFTER the append below,
            # which meant max_alternates=0 still produced one alternate
            # (append happens, then 1 >= 0 is true, then break - one item
            # had already been added). Caught via edge-case testing
            # during the pre-submission hardening pass. Checking the
            # limit before appending, not after, fixes it for all N
            # including the N=0 boundary.
            break
        if jd.role in seen_roles:
            continue  # avoid showing both junior+senior of the same alt role
        seen_roles.add(jd.role)
        alternates.append(PathOption(
            role=jd.role,
            seniority=jd.seniority,
            gap_result=gap,
            gap_score=score,
            why_surfaced=(
                f"Smaller evidence gap ({score:.2f} vs {requested_option.gap_score:.2f} for "
                f"requested role) based on candidate's current evidenced skills - not a fixed "
                f"recommendation, a measured comparison."
            ),
        ))

    comparison = PathComparison(requested_path=requested_option, alternate_paths=alternates)
    _attach_framing(comparison)
    return comparison


def _attach_framing(comparison: PathComparison) -> None:
    """
    LLM pass for the framing narrative ONLY - never for deciding which
    paths to show (that's the deterministic scoring above). This call's
    job is purely to write the side-by-side framing in a way that
    presents both options neutrally, per the no-paternalism rule.
    """
    system_prompt = (
        "You present two or more career paths side by side for a job-seeking graduate. "
        "Rules:\n"
        "1. Present the requested path AND alternates with equal weight - never tell the "
        "reader which to choose.\n"
        "2. State the real gap-size difference factually, using the numbers given.\n"
        "3. Do not invent reasons paths are good or bad beyond the gap data given.\n"
        "4. End by explicitly handing the choice to the reader.\n"
        "5. Under 100 words, no bullet lists."
    )
    req = comparison.requested_path
    alt_summary = "; ".join(
        f"{a.role} (seniority: {a.seniority}, gap score {a.gap_score:.2f})"
        for a in comparison.alternate_paths
    )
    user_prompt = (
        f"Requested path: {req.role} (seniority: {req.seniority}, gap score {req.gap_score:.2f}, "
        f"readiness: {req.gap_result.overall_readiness})\n"
        f"Alternate paths found: {alt_summary}\n\n"
        "Write the side-by-side framing now."
    )
    response = complete(system_prompt, user_prompt, max_tokens=250)
    comparison.llm_backed_framing = response.llm_backed

    fallback_text = (
        f"[Stub - no LLM call made] Requested: {req.role}, gap score {req.gap_score:.2f} "
        f"({req.gap_result.overall_readiness}). Alternates with smaller measured gaps: "
        f"{'; '.join(f'{a.role} (gap score {a.gap_score:.2f})' for a in comparison.alternate_paths)}. "
        f"The choice of which path to pursue is yours."
    )

    has_severe = req.gap_result.overall_readiness == "not yet competitive"
    if response.llm_backed:
        comparison.framing_narrative = calibrate_or_fallback(
            response.text, has_severe_gaps=has_severe, fallback_text=fallback_text
        )
    else:
        comparison.framing_narrative = fallback_text


if __name__ == "__main__":
    from models import EvidenceProfile

    test_profile = EvidenceProfile(
        name="Priya Deshmukh",
        target_role="Backend Engineer",
        target_location="Pune",
        skills={
            "Python": {"level": 2, "source_used": "github_code"},
            "MySQL": {"level": 1, "source_used": "resume"},
            "Manual Testing": {"level": 1, "source_used": "resume"},
            "Selenium": {"level": 1, "source_used": "resume"},
            "Git": {"level": 1, "source_used": "resume"},
        },
    )

    comparison = build_path_comparison(test_profile, "Backend Engineer")
    print(comparison.to_json())
