from __future__ import annotations

import hashlib
from typing import Any


CATEGORIES = {
    "functionality",
    "content_accuracy",
    "technical_accuracy",
    "code_or_command",
    "screenshot_or_output",
    "assessment_logic",
    "formatting",
    "clarity",
    "user_flow",
    "other",
}
SEVERITIES = {"critical", "high", "medium", "low", "suggestion", "unknown"}
CONFIDENCES = {"high", "medium", "low", "unknown"}

NORMALIZED_FIELDS = [
    "finding_id",
    "model",
    "prompt_id",
    "review_section",
    "issue_type",
    "punctuation_importance",
    "title",
    "category",
    "severity",
    "location",
    "evidence_from_source",
    "model_reasoning_summary",
    "expected_behavior",
    "actual_or_suspected_behavior",
    "recommendation",
    "confidence",
    "needs_manual_verification",
]


def normalize_findings(raw_findings: list[dict[str, Any]], model: str, prompt_id: str) -> list[dict[str, Any]]:
    normalized = []
    for index, item in enumerate(raw_findings, start=1):
        finding = {
            "finding_id": _finding_id(model, prompt_id, index, item),
            "model": model,
            "prompt_id": prompt_id,
            "review_section": _text(item.get("review_section")),
            "issue_type": _text(item.get("issue_type")),
            "punctuation_importance": _text(item.get("punctuation_importance")),
            "title": _text(item.get("title") or item.get("issue") or "Untitled finding"),
            "category": _enum(item.get("category"), CATEGORIES, "other"),
            "severity": _enum(item.get("severity"), SEVERITIES, "unknown"),
            "location": _text(item.get("location")),
            "evidence_from_source": _text(item.get("evidence_from_source") or item.get("evidence")),
            "model_reasoning_summary": _text(item.get("model_reasoning_summary") or item.get("reasoning") or item.get("rationale")),
            "expected_behavior": _text(item.get("expected_behavior")),
            "actual_or_suspected_behavior": _text(item.get("actual_or_suspected_behavior") or item.get("actual_behavior")),
            "recommendation": _text(item.get("recommendation") or item.get("fix")),
            "confidence": _enum(item.get("confidence"), CONFIDENCES, "unknown"),
            "needs_manual_verification": _bool(item.get("needs_manual_verification"), default=True),
        }
        normalized.append(finding)
    return normalized


def _finding_id(model: str, prompt_id: str, index: int, item: dict[str, Any]) -> str:
    explicit = item.get("finding_id")
    if isinstance(explicit, str) and explicit.strip() and explicit.strip().lower() not in {"string", "n/a", "na"}:
        return explicit.strip()
    fingerprint = "|".join(
        [
            model,
            prompt_id,
            str(index),
            _text(item.get("title")),
            _text(item.get("location")),
            _text(item.get("evidence_from_source") or item.get("evidence")),
        ]
    )
    digest = hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:10]
    return f"finding_{digest}"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _enum(value: Any, allowed: set[str], default: str) -> str:
    text = _text(value).lower().replace(" ", "_").replace("-", "_")
    return text if text in allowed else default


def _bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "1"}:
            return True
        if lowered in {"false", "no", "0"}:
            return False
    return default
