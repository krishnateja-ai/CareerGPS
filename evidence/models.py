"""
Shared data models for the evidence layer.

Why this file exists: resume_parser, github_analyzer, and reconciler all need
to produce/consume the same shapes. Without a shared contract, each module
invents its own dict structure and reconciliation becomes string-matching
guesswork. This is the schema that makes "evidence" a real, inspectable
artifact rather than a vague blob the LLM produces.
"""

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional
import json


class EvidenceSource(str, Enum):
    SELF_REPORTED = "self_reported"
    RESUME = "resume"
    GITHUB_CODE = "github_code"


class SkillLevel(str, Enum):
    """
    Ordinal, not a vague label. 1-5 scale used consistently across all
    sources so they're comparable. Defined once here so resume_parser,
    github_analyzer, and the self-rating form all map onto the same scale.
    """
    NONE = "0"          # no evidence found
    AWARENESS = "1"     # mentioned/used trivially, no depth
    BASIC = "2"         # can use fundamentals, no real structure/error handling
    WORKING = "3"       # functional code, some structure, inconsistent practices
    SOLID = "4"         # consistent good practices: tests, error handling, structure
    STRONG = "5"        # production-grade patterns, depth beyond fundamentals


@dataclass
class SkillSignal:
    """
    One observation about one skill, from one source.
    e.g. ("Python", SOLID, GITHUB_CODE, "found try/except in 3/5 files, one test file")
    """
    skill: str
    level: SkillLevel
    source: EvidenceSource
    rationale: str  # MUST be a concrete observation, never "seems good" - this is
                     # what makes the evidence auditable instead of vibes


@dataclass
class GitHubEvidence:
    repo_url: str
    fetched: bool
    error: Optional[str] = None
    languages: dict = field(default_factory=dict)       # {"Python": 80.0, "HTML": 20.0}
    files_analyzed: int = 0
    has_tests: bool = False
    has_error_handling: bool = False
    has_readme: bool = False
    avg_function_length: Optional[float] = None
    longest_function_lines: Optional[int] = None
    signals: list[SkillSignal] = field(default_factory=list)
    raw_notes: list[str] = field(default_factory=list)  # specific file:line observations


@dataclass
class ResumeEvidence:
    raw_text: str
    fetched: bool
    error: Optional[str] = None
    claimed_skills: list[str] = field(default_factory=list)
    experience_entries: list[dict] = field(default_factory=list)  # [{"role":..., "duration":..., "description":...}]
    education: dict = field(default_factory=dict)
    signals: list[SkillSignal] = field(default_factory=list)


@dataclass
class SelfReport:
    ratings: dict = field(default_factory=dict)  # {"Python": 3, "SQL": 2, ...}
    target_role: str = ""
    target_location: str = ""
    notes: str = ""


@dataclass
class DivergenceFlag:
    """
    The single most important artifact in this whole layer. This is what
    catches Scenario 1 from the brief (self-rated 3/5, evidence shows 1/5).
    If this list is empty across every skill for every profile, the
    reconciler isn't doing its job - real people almost always diverge
    somewhere.
    """
    skill: str
    self_rating: Optional[int]
    evidence_rating: Optional[int]
    gap: int  # self - evidence; positive = overconfident, negative = underconfident
    severity: str  # "minor" | "notable" | "major"
    explanation: str


@dataclass
class EvidenceProfile:
    """
    The final reconciled output of the evidence layer. This is what gets
    handed to the market/reasoning layer. Nothing downstream should ever
    read raw resume/github/self-report directly - they read this.
    """
    name: str
    target_role: str
    target_location: str
    skills: dict = field(default_factory=dict)       # {"Python": {"level": 2, "confidence": "high", ...}}
    divergences: list[DivergenceFlag] = field(default_factory=list)
    evidence_confidence: float = 0.0  # 0-1, lowered if a source failed/missing
    missing_sources: list[str] = field(default_factory=list)
    github: Optional[GitHubEvidence] = None
    resume: Optional[ResumeEvidence] = None
    self_report: Optional[SelfReport] = None

    def to_json(self) -> str:
        def _default(o):
            if hasattr(o, "__dict__"):
                return o.__dict__
            return str(o)
        return json.dumps(asdict(self), default=str, indent=2)
