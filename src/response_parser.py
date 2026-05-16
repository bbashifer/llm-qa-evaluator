from __future__ import annotations

import json
import re
from typing import Any


FENCE_PATTERN = re.compile(r"```(?:json)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)


def parse_findings(response_text: str) -> tuple[list[dict[str, Any]], str | None]:
    if not response_text or not response_text.strip():
        return [], "empty response text"

    candidates = _json_candidates(response_text)
    errors: list[str] = []
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
            continue
        findings = _coerce_findings(parsed)
        if findings is not None:
            return findings, None
        errors.append("parsed JSON did not contain a findings object/list")
    return [], "; ".join(errors) if errors else "no JSON object or array found"


def _json_candidates(text: str) -> list[str]:
    stripped = text.strip()
    candidates = [stripped]
    candidates.extend(match.group(1).strip() for match in FENCE_PATTERN.finditer(text))
    candidates.extend(_balanced_json_substrings(text))

    deduped: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate and candidate not in seen:
            seen.add(candidate)
            deduped.append(candidate)
    return deduped


def _balanced_json_substrings(text: str) -> list[str]:
    candidates: list[str] = []
    for open_char, close_char in (("{", "}"), ("[", "]")):
        start = text.find(open_char)
        end = text.rfind(close_char)
        if start != -1 and end != -1 and end > start:
            candidates.append(text[start : end + 1])
    return candidates


def _coerce_findings(parsed: Any) -> list[dict[str, Any]] | None:
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if not isinstance(parsed, dict):
        return None
    findings = parsed.get("findings")
    if isinstance(findings, list):
        return [item for item in findings if isinstance(item, dict)]
    if _looks_like_finding(parsed):
        return [parsed]
    return None


def _looks_like_finding(value: dict[str, Any]) -> bool:
    return any(key in value for key in ("title", "location", "recommendation", "severity", "category"))

