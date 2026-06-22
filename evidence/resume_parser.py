"""
Resume evidence extractor.

Why this exists as its own module: a resume is a *claim*, not evidence in
the same sense as code. The brief's evidence hierarchy (Scenario 1) puts
self-rating < resume claims < actual code, because a resume can say
"proficient in Python" with zero verification. So this module's job is
narrow: extract structured claims faithfully, WITHOUT inflating or
validating them. Validation/reconciliation happens later in reconciler.py,
not here. Keeping this separation means we can swap the PDF extraction
method (pypdf vs pdftotext vs OCR) without touching how claims get judged.

This module does NOT call an LLM by default - text extraction +
regex/heading-based structuring is deterministic and auditable. An LLM
parsing pass is offered as an optional upgrade (parse_with_llm) for messy
resumes where structure detection fails, going through llm_client.py so
the API key situation stays a one-file decision.
"""

import re
from pathlib import Path
from typing import Optional

from models import ResumeEvidence, SkillSignal, SkillLevel, EvidenceSource

# Common resume section headers, used to slice the document into parts.
SECTION_HEADERS = {
    "skills": re.compile(r"^\s*(technical\s+)?skills\b", re.IGNORECASE | re.MULTILINE),
    "experience": re.compile(r"^\s*(work\s+)?experience\b|internships?\b", re.IGNORECASE | re.MULTILINE),
    "education": re.compile(r"^\s*education\b", re.IGNORECASE | re.MULTILINE),
    "projects": re.compile(r"^\s*projects?\b", re.IGNORECASE | re.MULTILINE),
}

# A deliberately broad but bounded skill vocabulary. This is NOT meant to be
# exhaustive - it's meant to be inspectable. If a skill matters for a given
# target role and isn't here, the market layer's JD extraction will still
# catch the requirement; this list just helps us tag what the resume claims.
KNOWN_SKILLS = [
    "Python", "Java", "JavaScript", "TypeScript", "C++", "C", "SQL", "NoSQL",
    "React", "Node.js", "Django", "Flask", "Spring", "Express",
    "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Git", "Linux",
    "Machine Learning", "Deep Learning", "NLP", "Data Analysis", "Pandas",
    "NumPy", "TensorFlow", "PyTorch", "MongoDB", "PostgreSQL", "MySQL",
    "REST API", "GraphQL", "CI/CD", "Testing", "System Design", "DSA",
    "Data Structures", "Algorithms", "HTML", "CSS", "Tableau", "Power BI",
    "Excel", "R", "Selenium", "Manual Testing", "Automation Testing",
    # Communication/soft-skill vocabulary - without these, candidates with
    # genuine communication strength (e.g. from a testing/support role,
    # documentation work, or content writing) structurally score zero
    # evidence against DevRel/Technical Writer JDs no matter how strong
    # they actually are. This was a real gap caught during path_engine
    # testing: every candidate showed "not yet competitive" for these
    # roles purely because the vocabulary couldn't see the relevant
    # evidence, not because the evidence didn't exist.
    "Documentation", "Technical Writing", "Communication", "Bug Reporting",
    "Content Writing", "Public Speaking", "JIRA",
]


def extract_text_from_pdf(pdf_path: str) -> tuple[str, Optional[str]]:
    """Returns (text, error). Uses pypdf - resumes are text-heavy, not scanned."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(pdf_path)
        text = ""
        for page in reader.pages:
            text += (page.extract_text() or "") + "\n"
        if not text.strip():
            return "", "PDF text extraction returned empty - resume may be a scanned image."
        return text, None
    except Exception as e:
        return "", f"Failed to read PDF: {e}"


def _slice_section(text: str, header_pattern: re.Pattern, all_headers: list[re.Pattern]) -> str:
    """Grab text from a matched header until the next known header (or end)."""
    match = header_pattern.search(text)
    if not match:
        return ""
    start = match.end()
    end = len(text)
    for other_pattern in all_headers:
        if other_pattern is header_pattern:
            continue
        other_match = other_pattern.search(text, start)
        if other_match and other_match.start() < end:
            end = other_match.start()
    return text[start:end].strip()


def _find_claimed_skills(text: str) -> dict[str, bool]:
    """
    Returns {skill: self_qualified_as_basic}. Captures the (basic) / (beginner)
    qualifier some candidates honestly attach to a skill - this matters because
    "Java (basic)" is itself a self-report signal, distinct from an unqualified
    "Java" claim. Losing this nuance would mean the resume layer is flattening
    a candidate's own honesty about their level, which fights against the
    brief's whole point about preserving signal instead of erasing it.
    """
    found = {}
    for skill in KNOWN_SKILLS:
        pattern = re.escape(skill)
        match = re.search(rf"(?<![\w]){pattern}(?![\w])(\s*\((basic|beginner|familiar)\))?", text, re.IGNORECASE)
        if match:
            found[skill] = bool(match.group(1))

    # Post-pass dedup: bare "Testing" is redundant noise if a more specific
    # qualified form (Manual Testing / Automation Testing) was also found -
    # done as a second pass since KNOWN_SKILLS order can't guarantee the
    # specific variant is seen before the generic one.
    if "Testing" in found and ("Manual Testing" in found or "Automation Testing" in found):
        del found["Testing"]

    return found


def _extract_experience_entries(experience_text: str) -> list[dict]:
    """
    Heuristic line-grouping, not a full NLP parse. Looks for date ranges
    as anchors (e.g. "Jun 2024 - Aug 2024", "2023-2024") and treats the
    text around each as one entry. Good enough for structuring; the
    reconciler doesn't need perfect entity extraction, just usable chunks.
    """
    date_pattern = re.compile(
        r"(\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}\s*[-–to]+\s*"
        r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|[Pp]resent)\b"
        r"|\b\d{4}\s*[-–]\s*(?:\d{4}|[Pp]resent)\b)",
    )
    entries = []
    matches = list(date_pattern.finditer(experience_text))
    for i, m in enumerate(matches):
        start = max(0, m.start() - 150)  # grab some context before the date (role/company)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(experience_text)
        chunk = experience_text[start:end].strip()
        entries.append({
            "duration": m.group(0).strip(),
            "raw_text": chunk[:400],
        })
    if not entries and experience_text.strip():
        # No dates found - still capture the section so it isn't silently dropped
        entries.append({"duration": "unknown", "raw_text": experience_text.strip()[:600]})
    return entries


def parse_resume(pdf_path: str) -> ResumeEvidence:
    """
    Main entry point. Deterministic extraction - no LLM call here.
    Always returns a ResumeEvidence, never raises.
    """
    text, error = extract_text_from_pdf(pdf_path)
    if error:
        return ResumeEvidence(raw_text="", fetched=False, error=error)

    all_patterns = list(SECTION_HEADERS.values())

    skills_section = _slice_section(text, SECTION_HEADERS["skills"], all_patterns)
    experience_section = _slice_section(text, SECTION_HEADERS["experience"], all_patterns)
    education_section = _slice_section(text, SECTION_HEADERS["education"], all_patterns)
    projects_section = _slice_section(text, SECTION_HEADERS["projects"], all_patterns)

    # Search skills section primarily, but fall back to whole doc if section
    # detection failed (resume formats vary wildly) - claims should not be
    # silently lost just because our heading regex didn't match.
    search_text = skills_section if skills_section else text
    claimed_map = _find_claimed_skills(search_text)
    # Projects often mention tech stack too - merge in anything found there
    if projects_section:
        for skill, is_basic in _find_claimed_skills(projects_section).items():
            if skill not in claimed_map:
                claimed_map[skill] = is_basic

    # Experience section mentions are evidence of ACTUAL USE ("logged bugs
    # in JIRA"), which is a meaningfully different and arguably stronger
    # signal than a bare skills-list claim. Track these separately so the
    # signal rationale can say so, rather than flattening both into
    # identical "mentioned in resume" language.
    experience_used_skills = set()
    if experience_section:
        for skill, is_basic in _find_claimed_skills(experience_section).items():
            experience_used_skills.add(skill)
            if skill not in claimed_map:
                claimed_map[skill] = is_basic

    claimed_skills = list(claimed_map.keys())
    experience_entries = _extract_experience_entries(experience_section) if experience_section else []

    signals = [
        SkillSignal(
            skill=skill,
            # A self-qualified "(basic)" tag is itself evidence of honest
            # self-assessment, not a downgrade to punish - level stays
            # AWARENESS either way since resume mentions, qualified or not,
            # aren't verified competence. The qualifier is preserved in the
            # rationale so reconciler.py can use it as a corroborating signal
            # rather than a contradiction when comparing to self-ratings.
            level=SkillLevel.AWARENESS,
            source=EvidenceSource.RESUME,
            rationale=(
                f"'{skill}' described as actually used in a work/internship context "
                f"(found in experience section) - stronger signal than a bare skills-list "
                f"claim, but still not independently verified."
                if skill in experience_used_skills else
                f"'{skill}' mentioned in resume, self-qualified as basic/beginner. "
                f"This is a claim, not verified competence."
                if is_basic else
                f"'{skill}' mentioned in resume (skills or projects section). "
                f"This is a claim, not verified competence."
            ),
        )
        for skill, is_basic in claimed_map.items()
    ]

    return ResumeEvidence(
        raw_text=text,
        fetched=True,
        claimed_skills=claimed_skills,
        experience_entries=experience_entries,
        education={"raw_text": education_section[:500]} if education_section else {},
        signals=signals,
    )


if __name__ == "__main__":
    import sys
    import json
    from dataclasses import asdict

    if len(sys.argv) < 2:
        print("Usage: python resume_parser.py <path_to_resume.pdf>")
        sys.exit(1)

    evidence = parse_resume(sys.argv[1])
    print(json.dumps(asdict(evidence), indent=2, default=str))
