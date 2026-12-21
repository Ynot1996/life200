"""Sort a job into a broad job type, so visitors can pick what they want.

Rules, not machine learning, like the rest of the tagging. Three steps, first match wins:
1. Clear words in the title ("Junior Accountant", "Trainee Network Engineer").
2. The source's category, when the title is vague ("Graduate Engineer" in Engineering Jobs).
3. Vague title words ("Engineer", "Analyst") as a last resort.
Order matters within each step: "Data Centre Support Engineer" is support, not data, and
"Security Software Engineer" is security, not software.
"""

import re

ROLE_GROUPS = {  # in the order visitors see them
    "software": "Software development",
    "data": "Data and AI",
    "support": "IT support, networks and cloud",
    "security": "Cyber security",
    "qa": "Software testing and QA",
    "finance": "Finance and accounting",
    "engineering": "Engineering and manufacturing",
    "marketing": "Marketing, PR and design",
    "health": "Healthcare and science",
    "sales": "Sales and customer service",
    "people": "HR, legal and admin",
    "business": "Business, consulting and product",
    "other": "Other",
}

# Broad fields for the welcome step: icon, name, and the job types inside.
FIELDS: dict[str, tuple[str, str, list[str]]] = {
    "tech": (
        ":material/code:",
        "Technology",
        ["software", "data", "support", "security", "qa"],
    ),
    "business": (
        ":material/trending_up:",
        "Business and finance",
        ["finance", "business", "sales"],
    ),
    "science": (":material/science:", "Engineering and science", ["engineering", "health"]),
    "people": (":material/groups:", "Marketing, HR and legal", ["marketing", "people"]),
}

_CLEAR = [
    ("security", r"cyber|security|\bsoc\b|penetration|pen ?test|ethical hack|red team"),
    (
        "sales",
        r"\bsales\b|account (manager|executive|rep)|business development|"
        r"customer (service|success)|call cent(re|er)|retail|\bstore\b|\bshop\b",
    ),
    (
        "support",
        r"it support|technical support|help ?desk|service desk|network|infrastructure|"
        r"data ?cent(re|er)|\bcloud\b|devops|\bsre\b|"
        r"site reliability|sys ?admin|systems? (engineer|administrator)|\bit\b|\bict\b|desktop|"
        r"hardware",
    ),
    ("qa", r"\bqa\b|software test|\btester\b|test (engineer|analyst|automation)|quality assurance"),
    (
        "health",
        r"nurs|health|clinical|care (assistant|worker)|\bcarer\b|pharma|medical|patient|dental|"
        r"veterinar|biolog|chemist|laborator|life science|clinic|診所|real world evidence",
    ),
    (
        "data",
        r"\bdata\b|\bai\b|\bml\b|machine learning|artificial intelligence|analytics|"
        r"scientist|intelligence|\bbi\b|insight|automation|language model",
    ),
    (
        "software",
        r"software|developer|programmer|\bdev\b|full ?stack|front ?end|back ?end|web|mobile|"
        r"\bios\b|android|python|java|\.net|c#|c\+\+|react|エンジニア|開発|軟體|程式",
    ),
    (
        "finance",
        r"account(ant|ing|s)\b|audit|\btax\b|financ|actuar|payroll|bank|invest|asset|credit|"
        r"\brisk\b|insurance|underwrit|mortgage|treasury|quant|broking|財務|會計",
    ),
    (
        "engineering",
        r"mechanical|electrical|civil|structural|manufactur|chemical engineer|process engineer|"
        r"aerospace|automotive|surveyor|construction|\brail\b|energy|production|"
        r"maintenance|design engineer|materials",
    ),
    (
        "marketing",
        r"marketing|\bpr\b|public relations|advertis|brand|social media|content|copywrit|writer|"
        r"graphic|\bux\b|\bui\b|designer|creative|communications|行銷",
    ),
    (
        "people",
        r"\bhr\b|human resources|recruit|talent|people|legal|solicitor|paralegal|lawyer|"
        r"compliance|admin|receptionist|secretar|office assistant",
    ),
]

# Adzuna's category labels, for titles the rules above cannot place.
_CATEGORIES = {
    "Accounting & Finance Jobs": "finance",
    "Engineering Jobs": "engineering",
    "Manufacturing Jobs": "engineering",
    "Trade & Construction Jobs": "engineering",
    "PR, Advertising & Marketing Jobs": "marketing",
    "Creative & Design Jobs": "marketing",
    "Healthcare & Nursing Jobs": "health",
    "Scientific & QA Jobs": "health",
    "Sales Jobs": "sales",
    "Customer Services Jobs": "sales",
    "Retail Jobs": "sales",
    "HR & Recruitment Jobs": "people",
    "Legal Jobs": "people",
    "Admin Jobs": "people",
    "Consultancy Jobs": "business",
}

_VAGUE = [
    ("support", r"support|technician|field (service )?engineer"),
    ("data", r"research"),
    ("qa", r"\btest"),
    ("software", r"engineer|engineering|development|工程師"),
    (
        "business",
        r"product|business|project|consult|strategy|operation|analyst|commercial|procurement|"
        r"transformation|digital|management trainee|commerce|營運",
    ),
]


def _compile(rules: list[tuple[str, str]]) -> list[tuple[str, re.Pattern[str]]]:
    return [(group, re.compile(pattern, re.IGNORECASE)) for group, pattern in rules]


_CLEAR_RULES = _compile(_CLEAR)
_VAGUE_RULES = _compile(_VAGUE)


def role_group(title: str | None, category: str | None = None) -> str:
    """The job type key (see ROLE_GROUPS) for a job title and its source category."""
    text = title or ""
    for group, pattern in _CLEAR_RULES:
        if pattern.search(text):
            return group
    if category in _CATEGORIES:
        return _CATEGORIES[category]
    for group, pattern in _VAGUE_RULES:
        if pattern.search(text):
            return group
    return "other"


# ---------- Level ----------
# Every listed job is already junior (see tagging.py); this splits off internships. Mid-level
# and senior can join once Life200 collects those jobs.
LEVELS = {"intern": "Intern or placement", "junior": "Junior or graduate"}
_INTERN = re.compile(
    r"\bintern(ship)?s?\b|placement|year in industry|work experience|industrial trainee|"
    r"實習|工讀|インターン",
    re.IGNORECASE,
)


def job_level(title: str | None) -> str:
    """The level key (see LEVELS) for a junior job's title."""
    return "intern" if _INTERN.search(title or "") else "junior"
