"""Deterministic fact-guard: flags numbers, names, acronyms and credentials in text that the profile/JD don't support. Pure, no LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass

from forge_resume.profile import Profile

# Lowercase words that are often capitalised in prose but are not names.
COMMON_WORDS = frozenset(
    {
        "i", "i'm", "the", "a", "an", "and", "or", "but", "led", "built", "managed", "developed",
        "designed", "created", "delivered", "worked", "my", "our", "we", "in", "on", "at", "for",
        "with", "to", "of", "english", "from", "by", "as", "is", "was", "were", "be", "it", "this",
        "that", "then", "so", "if", "when", "while", "also", "across", "using", "into", "over",
        "improved", "reduced", "increased", "launched", "owned", "drove", "supported", "modest",
    }
)
MONTHS = frozenset(
    {
        "january", "february", "march", "april", "may", "june", "july", "august", "september",
        "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug",
        "sep", "sept", "oct", "nov", "dec",
    }
)
WEEKDAYS = frozenset(
    {
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "mon", "tue", "wed", "thu", "fri", "sat", "sun",
    }
)
CREDENTIAL_WORDS = frozenset({"certified", "licensed", "accredited", "chartered"})

_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?%?")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#\-]*")
_TOKEN_RE = re.compile(rf"(?P<num>{_NUM_RE.pattern})|(?P<word>{_WORD_RE.pattern})")
_BULLET_PREFIX = " \t-*•"


@dataclass
class FactSources:
    words: set[str]
    numbers: set[str]


def _norm_number(raw: str) -> str:
    value = raw.rstrip(",").replace("%", "").replace(",", "")
    if value.endswith(".0"):
        value = value[:-2]
    return value


def _words(text: str) -> set[str]:
    return {m.group().rstrip("-").lower() for m in _WORD_RE.finditer(text)}


def fact_sources(profile: Profile, jd_text: str = "", extra_facts: list[str] | None = None) -> FactSources:
    parts = [profile.basics.name, profile.basics.headline]
    for exp in profile.experience:
        parts += [exp.role, exp.company, *exp.bullets]
    for proj in profile.projects:
        parts += [proj.name, proj.description, *proj.bullets]
    parts += profile.skills
    parts += profile.facts
    parts.append(jd_text)
    if extra_facts:
        parts += extra_facts
    text = "\n".join(parts)
    return FactSources(
        words=_words(text),
        numbers={_norm_number(m.group()) for m in _NUM_RE.finditer(text)},
    )


def _sentence_initial(text: str, pos: int) -> bool:
    prefix = text[:pos].rstrip(_BULLET_PREFIX)
    return not prefix or prefix[-1] in ".!?\n"


def _check(m: re.Match[str], text: str, sources: FactSources) -> str | None:
    if m.group("num") is not None:
        tok = m.group("num").rstrip(",")
        return None if _norm_number(tok) in sources.numbers else tok
    tok = m.group("word").rstrip("-")
    low = tok.lower()
    if low in CREDENTIAL_WORDS:
        return None if low in sources.words else low
    if low in sources.words:
        return None
    if sum(c.isupper() for c in tok) >= 2 and tok.upper() == tok:
        return tok
    if tok[0].isupper() and not _sentence_initial(text, m.start()):
        if low not in COMMON_WORDS | MONTHS | WEEKDAYS:
            return tok
    return None


def unverified_facts(text: str, sources: FactSources) -> list[str]:
    flagged: list[str] = []
    seen: set[str] = set()
    for m in _TOKEN_RE.finditer(text):
        item = _check(m, text, sources)
        if item is not None and item not in seen:
            seen.add(item)
            flagged.append(item)
    return flagged
