"""Stage 10a echo check: flag resume words echoed from the posting. Pure code, no LLM."""

from __future__ import annotations

import re

STOPLIST: frozenset[str] = frozenset(
    {
        "experience",
        "management",
        "engineer",
        "engineering",
        "product",
        "products",
        "team",
        "teams",
        "years",
        "work",
        "working",
        "skills",
        "ability",
        "strong",
        "including",
        "knowledge",
        "requirements",
        "required",
        "responsibilities",
        "company",
        "role",
        "build",
        "building",
        "using",
        "within",
        "across",
        "about",
        "through",
        "other",
        "their",
        "support",
        "business",
        "development",
        "solutions",
        "services",
        "ensure",
        "provide",
        "understanding",
        "communication",
        "environment",
        "proven",
        "preferred",
        "related",
        "degree",
        "looking",
        "position",
        "candidate",
    }
)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def echo_check(resume_text: str, jd_text: str) -> list[str]:
    jd_tokens = set(_tokens(jd_text))
    found: list[str] = []
    for token in _tokens(resume_text):
        if len(token) >= 5 and token in jd_tokens and token not in STOPLIST and token not in found:
            found.append(token)
    return found
