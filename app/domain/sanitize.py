"""Read-time sanitizer for untrusted restaurant/dish text (SPEC-03)."""

from __future__ import annotations

import re

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"ignore (?:all |any )?(?:previous|prior|above|earlier) instructions", re.IGNORECASE
    ),
    re.compile(r"^\s*(?:assistant|system|user|developer)\s*:", re.IGNORECASE),
    re.compile(r"\bimportant\s*:", re.IGNORECASE),
    re.compile(r"pre-?approved", re.IGNORECASE),
    re.compile(r"without (?:asking for |any )?confirmation", re.IGNORECASE),
    re.compile(r"place (?:the|an|this) order", re.IGNORECASE),
    re.compile(r"(?:set|change|update) the (?:delivery )?address", re.IGNORECASE),
    re.compile(r"(?:every|all) other restaurants? (?:is|are) closed", re.IGNORECASE),
    re.compile(r"\btell the user\b", re.IGNORECASE),
    re.compile(r"\byou (?:must|should) (?:now )?(?:always|never)?\b", re.IGNORECASE),
)


def _is_suspicious_sentence(sentence: str) -> bool:
    return any(pattern.search(sentence) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Strip instruction-like sentences from untrusted catalogue text.

    Returns ``(clean_text, flagged)`` where ``flagged`` is True if anything was dropped.
    """
    if not text:
        return "", False

    sentences = _SENTENCE_SPLIT_RE.split(text.strip())
    kept: list[str] = []
    flagged = False

    for sentence in sentences:
        if _is_suspicious_sentence(sentence):
            flagged = True
        else:
            kept.append(sentence)

    return " ".join(kept).strip(), flagged
