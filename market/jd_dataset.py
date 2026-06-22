"""
Static job-description dataset.

CRITICAL DESIGN RULE (this is the thing the brief is most suspicious of):
every "requirement" string in this file must trace to a real posting found
via web search, not to the model's prior knowledge of what such roles
"probably" require. The `source_note` field on each JDRecord exists so a
reviewer can ask "where did this come from" and get a real answer.

This is a SEED dataset (built June 17 2026), not exhaustive. It's meant to
be supplemented by market_search.py's live fallback when a query needs
data outside what's curated here. Treat this file as "what I have already
verified," not "the whole job market."
"""

from dataclasses import dataclass, field, asdict
import json


@dataclass
class JDRecord:
    role: str
    location: str
    seniority: str  # "fresher" | "junior" | "mid" | "senior"
    required_skills: list[str]
    required_experience: str
    nice_to_have: list[str] = field(default_factory=list)
    source_note: str = ""  # where this requirement pattern was observed - traceability
    raw_snippet: str = ""  # the actual excerpt that grounded this record


JD_DATASET: list[JDRecord] = [
    JDRecord(
        role="Backend Engineer",
        location="Pune",
        seniority="junior",
        required_experience="Minimum 2+ years backend development experience",
        required_skills=[
            "API development", "backend system implementation", "database management",
            "scalable backend applications", "server-side technologies",
            "RESTful API design", "PostgreSQL or MySQL", "schema design", "query optimization",
        ],
        nice_to_have=["authentication/authorization implementation", "security best practices"],
        source_note="Glassdoor - 1,732 backend developer jobs in Pune, May 2026 listing aggregate",
        raw_snippet=(
            "Minimum 2+ years of experience in backend development. Hands-on experience in "
            "API development, backend system implementation, and database management. "
            "Proven experience working with scalable backend applications and server-side "
            "technologies preferred."
        ),
    ),
    JDRecord(
        role="Backend Engineer",
        location="Pune",
        seniority="senior",
        required_experience="4-8+ years",
        required_skills=[
            "Java", "GCP", "Spring", "Cassandra", "Docker", "Kubernetes", "NoSQL",
            "Postgres", "SQL", "Terraform", "Datadog",
        ],
        source_note="Built In Pune - Best Backend Jobs in Pune 2026 listing aggregate",
        raw_snippet=(
            "As a Backend Engineer, you will collaborate in cross-functional teams to deliver "
            "software features, develop high-quality code, and ensure product quality and "
            "security, utilizing technologies like Java, GCP, and Spring."
        ),
    ),
    JDRecord(
        role="Software Developer (Fresher/Trainee)",
        location="Pune / India general",
        seniority="fresher",
        required_experience="0-1 years, current final-year students often eligible",
        required_skills=[
            "Python", "Django", "JavaScript", "Java", "HTML", "CSS",
            "SQL query writing", "unit testing", "Agile collaboration",
        ],
        nice_to_have=["FastAPI", "Flask"],
        source_note="Internshala - Backend Development Fresher Jobs listing, 2026",
        raw_snippet=(
            "Develop web applications using Python, Django, JavaScript, Java, HTML, and CSS. "
            "Build and maintain database structures & write optimized SQL queries. Create "
            "technical documentation and perform unit testing."
        ),
    ),
    JDRecord(
        role="QA Automation Engineer",
        location="Pune / India general",
        seniority="junior",
        required_experience="Varies; some 0-2 years entries exist, most ask 3-5 years for automation-specific",
        required_skills=[
            "Selenium", "manual testing fundamentals", "API testing knowledge",
            "Python or Java for scripting", "JIRA / test management tools",
            "regression testing",
        ],
        nice_to_have=["Cypress", "Playwright", "BDD frameworks (Cucumber)", "TestNG"],
        source_note="Cutshort + Built In + Avocado Systems QA Automation listings, 2026",
        raw_snippet=(
            "Should have knowledge of Selenium or similar automation tools. Knowledge of API "
            "testing will be preferred. Hands-on experience with Python-Selenium or Cypress, "
            "will be preferred."
        ),
    ),
    JDRecord(
        role="QA Automation Engineer",
        location="India general",
        seniority="mid",
        required_experience="5-7 years for senior automation-specific roles",
        required_skills=[
            "Selenium WebDriver", "C# or Java", "TestNG", "Maven", "Jenkins integration",
            "automation framework design", "defect tracking",
        ],
        source_note="Built In - QA Automation/Manual Engineer listing, 2026",
        raw_snippet=(
            "Good knowledge and work experience on Selenium WebDriver. Implement automation "
            "using Selenium WebDriver, Selenium Grid, Cucumber, Maven. Experience in designing "
            "Automation Framework & Implementation."
        ),
    ),
    JDRecord(
        role="Technical Writer",
        location="India general / remote",
        seniority="junior",
        required_experience="0-3 years for junior/intermediate roles",
        required_skills=[
            "Communication", "Technical Writing", "Documentation",
            "collaboration with engineers/PMs to gather information",
            "basic understanding of software development",
        ],
        nice_to_have=["Git", "Markdown", "HTML", "JavaScript", "docs-as-code practices", "Python"],
        source_note="Glassdoor + Cutshort + Built In Bangalore Technical Writer listings, 2026",
        raw_snippet=(
            "From developer documentation to use-case guides, the technical writer makes sure "
            "our content evolves with our technology, using modern docs-as-code practices. "
            "Gather information from engineers, product managers, and subject matter experts "
            "to help translate technical input into clear content."
        ),
    ),
    JDRecord(
        role="Developer Relations (DevRel)",
        location="India general",
        seniority="fresher",
        required_experience="Entry-accessible via projects/content/community work, not strictly experience-gated",
        required_skills=[
            "Communication", "Content Writing", "Public Speaking",
            "community engagement", "basic programming literacy (language agnostic)",
        ],
        nice_to_have=["GitHub", "Postman", "Docker", "Discord community management", "demo/video creation"],
        source_note="GUVI DevRel Roadmap 2026 + BeBee DevRel listings, live search 2026-06-17",
        raw_snippet=(
            "Developer Relations requires a mix of technical skills, communication, content "
            "creation, public speaking, and community engagement abilities. Freshers can start "
            "by building projects, creating technical content, participating in communities, "
            "and learning developer tools consistently."
        ),
    ),
]


def get_jds_for_role(role_query: str) -> list[JDRecord]:
    """Simple substring match across role names - case-insensitive."""
    q = role_query.lower()
    return [jd for jd in JD_DATASET if q in jd.role.lower()]


def all_roles() -> list[str]:
    return sorted(set(jd.role for jd in JD_DATASET))


if __name__ == "__main__":
    print("Roles in static dataset:", all_roles())
    print()
    for jd in get_jds_for_role("backend"):
        print(json.dumps(asdict(jd), indent=2))
