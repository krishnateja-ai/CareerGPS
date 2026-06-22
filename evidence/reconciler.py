"""
The reconciliation engine.

This is the single most scrutinized module in the whole system, because
this is where Scenario 1 from the brief lives directly: self-rating says
3/5, GitHub code says 1/5 - whose number wins, and what do we do with the
disagreement?

The rule, stated once so it's auditable everywhere:
  EVIDENCE OUTRANKS CLAIMS OUTRANKS SELF-REPORT, when they conflict.
  GitHub code > Resume claim > Self-rating.
  But disagreement itself is never silently discarded - it becomes a
  DivergenceFlag, because the disagreement is diagnostic information
  (e.g. "doesn't yet know what good code looks like" is a different
  problem than "needs more practice").

This module does NOT call an LLM. Reconciliation here is a deterministic
merge with explicit precedence rules - that's what makes it auditable.
If a reviewer asks "why does the system say Priya is level 2 in Python,
not the 3 she claimed," the answer must be traceable to this code, not to
an opaque model call.
"""

from models import (
    EvidenceProfile, DivergenceFlag, GitHubEvidence, ResumeEvidence,
    SelfReport, SkillLevel, EvidenceSource,
)


def _level_to_int(level) -> int:
    if level is None:
        return None
    if isinstance(level, SkillLevel):
        return int(level.value)
    return int(level)


def _severity(gap: int) -> str:
    abs_gap = abs(gap)
    if abs_gap == 0:
        return "none"
    if abs_gap == 1:
        return "minor"
    if abs_gap == 2:
        return "notable"
    return "major"


def reconcile(
    self_report: SelfReport,
    resume: ResumeEvidence,
    github: GitHubEvidence,
    name: str = "Candidate",
) -> EvidenceProfile:
    """
    Main entry point. Always returns an EvidenceProfile - degrades gracefully
    if any one source failed (per the resilience requirement: one failed
    evidence source should reduce confidence, not block the whole pipeline).
    """
    missing_sources = []
    if not resume.fetched:
        missing_sources.append(f"resume (error: {resume.error})")
    if not github.fetched:
        missing_sources.append(f"github (error: {github.error})")
    if not self_report.ratings:
        missing_sources.append("self_report (no ratings provided)")

    # Build a per-skill view: what does each source say?
    all_skills = set(self_report.ratings.keys())
    all_skills.update(resume.claimed_skills)
    for sig in github.signals:
        all_skills.add(sig.skill)

    skills_out = {}
    divergences = []

    for skill in sorted(all_skills):
        self_level = self_report.ratings.get(skill)  # int 0-5 or None

        resume_level = None
        resume_rationale = None
        for sig in resume.signals:
            if sig.skill == skill:
                resume_level = _level_to_int(sig.level)
                resume_rationale = sig.rationale

        github_level = None
        github_rationale = None
        for sig in github.signals:
            if sig.skill == skill:
                github_level = _level_to_int(sig.level)
                github_rationale = sig.rationale

        # Precedence: github > resume > self. Take the highest-precedence
        # source that actually has data for this skill.
        if github_level is not None:
            final_level = github_level
            final_source = EvidenceSource.GITHUB_CODE
            final_rationale = github_rationale
        elif resume_level is not None:
            final_level = resume_level
            final_source = EvidenceSource.RESUME
            final_rationale = resume_rationale
        elif self_level is not None:
            final_level = self_level
            final_source = EvidenceSource.SELF_REPORTED
            final_rationale = "No corroborating evidence found - relying on self-report alone."
        else:
            continue  # skill mentioned nowhere with a level, skip

        skills_out[skill] = {
            "level": final_level,
            "source_used": final_source.value,
            "rationale": final_rationale,
            "self_rating": self_level,
            "resume_signal": resume_level,
            "github_signal": github_level,
        }

        # Divergence check: compare self-report against whichever evidence
        # (github or resume) is the strongest available corroborating
        # source. We only flag when self-report AND at least one evidence
        # source both exist - no evidence means nothing to diverge against.
        evidence_level = github_level if github_level is not None else resume_level
        if self_level is not None and evidence_level is not None:
            gap = self_level - evidence_level
            if gap != 0:
                direction = "overconfident" if gap > 0 else "underconfident"
                divergences.append(DivergenceFlag(
                    skill=skill,
                    self_rating=self_level,
                    evidence_rating=evidence_level,
                    gap=gap,
                    severity=_severity(gap),
                    explanation=(
                        f"Self-rated {self_level}/5, but evidence "
                        f"({'GitHub code' if github_level is not None else 'resume'}) "
                        f"suggests {evidence_level}/5. Candidate appears {direction} "
                        f"in this skill. Evidence basis: {final_rationale}"
                    ),
                ))

    # Confidence: starts at 1.0, reduced for each missing source and for
    # heavy reliance on self-report-only skills (no corroboration at all).
    confidence = 1.0
    confidence -= 0.25 * len(missing_sources)
    self_only_count = sum(1 for s in skills_out.values() if s["source_used"] == "self_reported")
    if skills_out:
        confidence -= 0.3 * (self_only_count / len(skills_out))
    confidence = max(0.0, min(1.0, round(confidence, 2)))

    return EvidenceProfile(
        name=name,
        target_role=self_report.target_role,
        target_location=self_report.target_location,
        skills=skills_out,
        divergences=divergences,
        evidence_confidence=confidence,
        missing_sources=missing_sources,
        github=github,
        resume=resume,
        self_report=self_report,
    )


if __name__ == "__main__":
    import json
    from resume_parser import parse_resume
    from github_analyzer import analyze_github_repo

    # End-to-end test using Priya's resume + a code sample matching her
    # described skill level, with a self-report that deliberately
    # overstates Python (as the brief's Scenario 1 describes).
    resume_evidence = parse_resume("/home/claude/careergps/data/priya_resume.pdf")
    github_evidence = analyze_github_repo("https://github.com/krishna17092004/SkillUp")

    self_report = SelfReport(
        ratings={"Python": 3, "MySQL": 2, "Manual Testing": 3, "Git": 2},
        target_role="Backend Engineer",
        target_location="Pune",
    )

    profile = reconcile(self_report, resume_evidence, github_evidence, name="Priya Deshmukh")
    print(profile.to_json())
