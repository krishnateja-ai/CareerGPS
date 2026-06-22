"""
Gap analysis engine.

Design decision worth stating explicitly: the GAP DETECTION ITSELF is
deterministic set comparison (evidence profile skills vs JD required
skills), not an LLM call. Why: "does this candidate have evidence of
skill X that this JD requires" is answerable by direct lookup against
EvidenceProfile.skills - asking an LLM to do this introduces a chance of
hallucinated or inconsistent gap-finding for something that doesn't need
judgment, just matching.

The LLM (via llm_client) is used ONLY for the second pass: turning a list
of structured gaps into a calibrated, honest-but-not-discouraging
narrative. That's a real judgment task (tone, framing, what to lead with)
which is why it's separated from the matching logic - per the brief's own
distinction between retrieval/matching and reasoning/judgment.
"""

import sys
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "evidence"))
sys.path.insert(0, str(Path(__file__).parent.parent / "market"))

from models import EvidenceProfile
from jd_dataset import JDRecord
from llm_client import complete, safe_json_parse
from honesty_calibrator import HONESTY_SYSTEM_PROMPT, calibrate_or_fallback


@dataclass
class SkillGap:
    skill: str
    required_by_jd: bool
    candidate_level: int  # 0-5, from evidence profile; 0 if no evidence at all
    candidate_has_evidence: bool
    gap_severity: str  # "none" | "minor" | "moderate" | "severe"
    note: str


@dataclass
class GapAnalysisResult:
    target_role: str
    jd_seniority: str
    jd_source_note: str
    matched_skills: list[str] = field(default_factory=list)  # candidate has evidence for these
    gaps: list[SkillGap] = field(default_factory=list)
    overall_readiness: str = ""  # "not yet competitive" | "close" | "competitive"
    readiness_rationale: str = ""
    narrative: str = ""  # the honesty-calibrated explanation, if LLM call succeeded
    llm_backed_narrative: bool = False

    def to_json(self):
        import json
        return json.dumps(asdict(self), indent=2, default=str)


# Maps free-text JD requirement strings onto our skill vocabulary where
# possible. JD requirement phrasing varies ("RESTful API design" vs "REST
# API") so this does loose matching - it's intentionally conservative,
# erring toward "no evidence found" rather than guessing a match that
# isn't really there.
def _normalize_skill_name(s: str) -> str:
    return s.lower().strip()


def _fuzzy_skill_match(jd_skill: str, evidence_skills: dict) -> tuple[bool, int]:
    """
    Returns (has_evidence, level). Tries exact match first, then word-level
    overlap in both directions.

    IMPORTANT BUG HISTORY: an earlier version used naive substring
    containment (`jd_norm in ev_norm or ev_norm in jd_norm`), which silently
    matched single-character evidence skills like "C" against any JD phrase
    containing the letter c anywhere - e.g. "C" matched inside "schema
    design" and "scalable backend applications". This was caught during
    orchestrator testing (run_careergps.py producing different gap scores
    than the standalone path_engine test) and is exactly the kind of bug
    that would have shipped wrong numbers into the submission undetected.
    Fixed by requiring whole-word overlap instead of raw substring
    containment, and by requiring the evidence skill name to be at least
    3 characters before attempting any substring-style match at all.
    """
    jd_norm = _normalize_skill_name(jd_skill)
    jd_words = set(re.findall(r"[a-z0-9]+", jd_norm))

    for ev_skill, ev_data in evidence_skills.items():
        ev_norm = _normalize_skill_name(ev_skill)

        if jd_norm == ev_norm:
            return True, ev_data["level"]

        # Guard against short/ambiguous evidence skill names (e.g. "C", "R")
        # matching as a substring of an unrelated longer phrase.
        if len(ev_norm) < 3:
            ev_words = set(re.findall(r"[a-z0-9]+", ev_norm))
            if ev_words and ev_words.issubset(jd_words):
                return True, ev_data["level"]
            continue

        # Whole-word containment: every word in the shorter normalized
        # skill name must appear as a whole word in the other - this
        # catches "MySQL" inside "PostgreSQL or MySQL" correctly while
        # rejecting "C" inside "schema design" (since {"c"} is not a
        # subset of {"schema","design"} as whole words... but IS a
        # substring, which is exactly the bug being fixed).
        ev_words = set(re.findall(r"[a-z0-9]+", ev_norm))
        if ev_words and ev_words.issubset(jd_words):
            return True, ev_data["level"]
        if jd_words and jd_words.issubset(ev_words):
            return True, ev_data["level"]

    return False, 0


def _severity_for_gap(required: bool, level: int) -> str:
    if not required:
        return "none"
    if level >= 3:
        return "minor"   # has working-level evidence, JD wants it - small gap if any
    if level >= 1:
        return "moderate"  # some awareness/claim but not demonstrated competence
    return "severe"  # no evidence at all for a required skill


def analyze_gap(profile: EvidenceProfile, jd: JDRecord) -> GapAnalysisResult:
    """
    Deterministic core. Always returns a result - this part never depends
    on LLM availability, so the pipeline produces real, inspectable gap
    data even in stub mode.
    """
    matched = []
    gaps = []

    for jd_skill in jd.required_skills:
        has_evidence, level = _fuzzy_skill_match(jd_skill, profile.skills)
        severity = _severity_for_gap(required=True, level=level)

        if severity == "minor":
            matched.append(jd_skill)

        note = (
            f"Evidence found at level {level}/5"
            if has_evidence else
            "No evidence found in resume, GitHub, or self-report for this requirement."
        )

        gaps.append(SkillGap(
            skill=jd_skill,
            required_by_jd=True,
            candidate_level=level,
            candidate_has_evidence=has_evidence,
            gap_severity=severity,
            note=note,
        ))

    severe_count = sum(1 for g in gaps if g.gap_severity == "severe")
    moderate_count = sum(1 for g in gaps if g.gap_severity == "moderate")
    total = len(gaps)

    if total == 0:
        readiness = "competitive"
        rationale = "No required skills listed to compare against."
    elif severe_count / total > 0.5:
        readiness = "not yet competitive"
        rationale = f"{severe_count} of {total} required skills have no evidence at all."
    elif severe_count == 0 and moderate_count / total < 0.3:
        readiness = "competitive"
        rationale = f"Most required skills ({len(matched)}/{total}) have working-level evidence."
    else:
        readiness = "close"
        rationale = (
            f"{moderate_count} skills are claimed but not yet demonstrated with strong "
            f"evidence; {severe_count} have no evidence yet."
        )

    result = GapAnalysisResult(
        target_role=jd.role,
        jd_seniority=jd.seniority,
        jd_source_note=jd.source_note,
        matched_skills=matched,
        gaps=gaps,
        overall_readiness=readiness,
        readiness_rationale=rationale,
    )

    _attach_narrative(result, profile)
    return result


def _attach_narrative(result: GapAnalysisResult, profile: EvidenceProfile) -> None:
    """
    Second pass: ask the LLM to turn the structured gap data into an
    honest, agency-preserving narrative. This is where the
    "honest-without-discouraging" design constraint actually gets
    enforced as a prompt rule - not vibes, an explicit instruction with
    explicit forbidden moves.
    """
    severe_gaps = [g.skill for g in result.gaps if g.gap_severity == "severe"]
    moderate_gaps = [g.skill for g in result.gaps if g.gap_severity == "moderate"]

    # Uses the SHARED honesty rules (honesty_calibrator.py) rather than a
    # locally-written prompt - this guarantees gap_analysis and path_engine
    # enforce the exact same honesty constraints instead of two slightly
    # different hand-written versions drifting apart over time.
    user_prompt = (
        f"Target role: {result.target_role} ({result.jd_seniority} level)\n"
        f"Overall readiness: {result.overall_readiness}\n"
        f"Readiness rationale: {result.readiness_rationale}\n"
        f"Skills with no evidence at all: {severe_gaps}\n"
        f"Skills claimed/partially evidenced but not strong: {moderate_gaps}\n"
        f"Matched/strong skills: {result.matched_skills}\n\n"
        "Write the assessment now. Maximum 120 words."
    )

    response = complete(HONESTY_SYSTEM_PROMPT, user_prompt, max_tokens=300)
    result.llm_backed_narrative = response.llm_backed

    fallback_text = (
        f"[Stub - no LLM call made] Based on structured matching alone: "
        f"readiness for {result.target_role} is '{result.overall_readiness}'. "
        f"{result.readiness_rationale} "
        f"Skills with zero evidence: {', '.join(severe_gaps) if severe_gaps else 'none'}."
    )

    if response.llm_backed:
        # Enforce the deterministic honesty check even on real LLM output -
        # a model can still produce a discouraging or hollow-positive
        # narrative despite instructions, so this is a hard backstop, not
        # a redundant formality.
        result.narrative = calibrate_or_fallback(
            response.text, has_severe_gaps=bool(severe_gaps), fallback_text=fallback_text
        )
    else:
        result.narrative = fallback_text


if __name__ == "__main__":
    # Quick smoke test using a minimal hand-built profile (full pipeline
    # test happens in evals/ once path_engine exists too)
    from models import EvidenceProfile
    from jd_dataset import get_jds_for_role

    test_profile = EvidenceProfile(
        name="Priya Deshmukh",
        target_role="Backend Engineer",
        target_location="Pune",
        skills={
            "Python": {"level": 2, "source_used": "github_code"},
            "MySQL": {"level": 1, "source_used": "resume"},
            "Manual Testing": {"level": 1, "source_used": "resume"},
            "Git": {"level": 1, "source_used": "resume"},
        },
    )

    backend_jd = get_jds_for_role("backend")[0]  # junior Pune backend JD
    result = analyze_gap(test_profile, backend_jd)
    print(result.to_json())
