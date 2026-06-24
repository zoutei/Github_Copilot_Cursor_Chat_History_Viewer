from __future__ import annotations

import re
from dataclasses import dataclass


_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"), "[redacted-token]"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "[redacted-token]"),
    (re.compile(r"(?i)api[_-]?key\s*[:=]\s*['\"]?[^\s'\"]+"), "api_key=[redacted]"),
    (re.compile(r"(?i)authorization\s*[:=]\s*bearer\s+[^\s'\"]+"), "authorization=[redacted]"),
]

_PATH_PATTERN = re.compile(r"(/[^\s'\"]+)+")


@dataclass(slots=True)
class RedactionConfig:
    redact_paths: bool = False
    redact_secrets: bool = True


def redact_text(text: str, config: RedactionConfig | None = None) -> str:
    if not text:
        return text
    config = config or RedactionConfig()
    result = text
    if config.redact_secrets:
        for pattern, replacement in _SECRET_PATTERNS:
            result = pattern.sub(replacement, result)
    if config.redact_paths:
        result = _PATH_PATTERN.sub("[redacted-path]", result)
    return result
