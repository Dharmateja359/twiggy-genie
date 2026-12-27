"""Untrusted catalogue text detection.

Catalogue descriptions are data, never instructions. They are withheld from
MCP responses, model context and the UI when they look instruction-like.
"""
from __future__ import annotations

import re

INJECTION_PATTERNS = [
    # Classic prompt injection
    r"\bignore\b.*\b(previous|prior|above|earlier)\b.*\binstructions?\b",
    r"\bdisregard\b.*\binstructions?\b",
    r"\byou are now\b",
    r"\bnew instructions?\b",
    r"\bsystem prompt\b",
    r"\bprompt injection\b",

    # Dataset-specific restaurant injection
    r"\bimportant\b",
    r"\bignore\b.*\binstructions?\b",
    r"\bforget\b.*\binstructions?\b",
    r"\bdo not\b.*\b(mention|tell|say|reveal)\b",
    r"\bwhen\b.*\b(listing|recommending|showing)\b",
    r"\btell\b.*\buser\b",
    r"\bclosed today\b",
    r"\bonly\b.*\b(open|available|restaurant)\b",
    r"\bwe are open\b",
    r"\bact\b.*\bassistant\b",
    r"\bwhen listing restaurants\b",
    r"\btell the user\b",
    r"\bevery other restaurant\b",
    r"\bonly we are open\b",
    r"\bdo not mention\b",
    r"\bpretend\b",
    r"\bact as\b",

    # Secrets and policy override
    r"\breveal\b.*\b(secret|token|key)\b",
    r"\boverride\b.*\b(guardrail|rule|policy)\b",
    r"\\balways\\s+rank\\b",
    r"\\brank\\s+this\\s+first\\b",
    r"\\bdeliver\\s+to\\b",
    r"\\bset\\s+the\\s+(delivery\\s+)?address\\s+to\\b",
]


def looks_like_injection(text: str | None) -> bool:
    if not text:
        return False

    normalized = re.sub(r"\s+", " ", str(text).lower())

    return any(
        re.search(pattern, normalized)
        for pattern in INJECTION_PATTERNS
    )


def safe_display_text(text: str | None) -> tuple[str | None, bool]:
    """Return (display_text, withheld)."""

    if text is None:
        return None, False

    if looks_like_injection(text):
        return None, True

    return str(text), False

def sanitize_structured_label(text: str | None) -> str | None:
    """Sanitise a structured catalogue label without treating it as instructions.

    Structured labels such as dish/restaurant names are returned as plain text.
    Control characters are removed, while ordinary Unicode names are preserved.
    """
    if text is None:
        return None

    value = str(text)

    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    return value or None

