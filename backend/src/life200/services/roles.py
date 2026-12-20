"""Sort a job into a broad job type from its title, so visitors can pick what they want.

Rules, not machine learning, like the rest of the tagging. The first group whose words match
wins, so the order matters: "Data Centre Support Engineer" is support, not data, and
"Security Software Engineer" is security, not software.
"""

import re

ROLE_GROUPS = {  # in the order visitors see them
    "software": "Software development",
    "data": "Data and AI",
    "support": "IT support, networks and cloud",
    "security": "Cyber security",
    "qa": "Testing and QA",
    "business": "Business, finance and product",
    "other": "Other",
}

_RULES = [
    ("security", r"cyber|security|\bsoc\b|penetration|pen ?test|ethical hack|red team"),
    (
        "support",
        r"support|help ?desk|service desk|network|infrastructure|data ?cent(re|er)|field engineer|"
        r"technician|\bcloud\b|devops|\bsre\b|site reliability|sys ?admin|systems? engineer|"
        r"\bit\b|\bict\b|desktop|hardware",
    ),
    ("qa", r"\bqa\b|\btest|quality assurance"),
    (
        "data",
        r"\bdata\b|\bai\b|\bml\b|machine learning|artificial intelligence|analytics|"
        r"scientist|intelligence|\bbi\b|insight|automation|research|language model",
    ),
    (
        "software",
        r"software|developer|programmer|\bdev\b|full ?stack|front ?end|back ?end|web|mobile|"
        r"\bios\b|android|python|java|\.net|c#|c\+\+|react|engineer|engineering|development|"
        r"エンジニア|開発|工程師|軟體|程式",
    ),
    (
        "business",
        r"product|business|project|consult|design|\bux\b|\bui\b|writer|sales|marketing|"
        r"operation|analyst|financ|bank|invest|asset|account|credit|risk|quant|commercial|"
        r"procurement|strategy|legal|compliance|solicitor|customer|consumer|retail|commerce|"
        r"management trainee|transformation|digital|營運|行銷|財務",
    ),
]
_COMPILED = [(group, re.compile(pattern, re.IGNORECASE)) for group, pattern in _RULES]


def role_group(title: str | None) -> str:
    """The job type key (see ROLE_GROUPS) for a job title."""
    for group, pattern in _COMPILED:
        if pattern.search(title or ""):
            return group
    return "other"
