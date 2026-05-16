from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterable


def find_duplicate_groups(findings: list[dict[str, str]], threshold: float = 0.68) -> dict[str, str]:
    groups: dict[str, str] = {}
    group_index = 1
    for i, finding in enumerate(findings):
        finding_id = finding.get("finding_id", "")
        if not finding_id or finding_id in groups:
            continue
        group_members = [finding_id]
        for other in findings[i + 1 :]:
            other_id = other.get("finding_id", "")
            if not other_id or other_id in groups:
                continue
            if similarity(_finding_text(finding), _finding_text(other)) >= threshold:
                group_members.append(other_id)
        if len(group_members) > 1:
            group_name = f"dup_group_{group_index:03d}"
            group_index += 1
            for member in group_members:
                groups[member] = group_name
    return groups


def duplicate_summary(findings: list[dict[str, str]], threshold: float = 0.68) -> dict[str, list[str]]:
    groups = find_duplicate_groups(findings, threshold)
    grouped: dict[str, list[str]] = defaultdict(list)
    for finding_id, group in groups.items():
        grouped[group].append(finding_id)
    return dict(grouped)


def similarity(left: str, right: str) -> float:
    left_tokens = set(_tokens(left))
    right_tokens = set(_tokens(right))
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(left_tokens & right_tokens)
    union = len(left_tokens | right_tokens)
    return overlap / union if union else 0.0


def _finding_text(finding: dict[str, str]) -> str:
    return " ".join(
        [
            finding.get("title", ""),
            finding.get("category", ""),
            finding.get("location", ""),
            finding.get("evidence_from_source", ""),
            finding.get("recommendation", ""),
        ]
    )


def _tokens(text: str) -> Iterable[str]:
    for token in re.findall(r"[a-zA-Z0-9_]{3,}", text.lower()):
        yield token

