from __future__ import annotations

from pathlib import Path
from typing import Any

from .dedupe import find_duplicate_groups
from .finding_normalizer import NORMALIZED_FIELDS
from .utils import read_csv, read_json, write_csv


MANUAL_LABEL_OPTIONS = [
    "valid_issue",
    "false_positive",
    "useful_suggestion",
    "duplicate",
    "too_generic",
    "needs_manual_verification",
    "missed_known_issue",
    "not_enough_evidence",
]

MANUAL_REVIEW_FIELDS = [
    *NORMALIZED_FIELDS,
    "possible_duplicate_group",
    "manual_label",
    "manual_notes",
    "final_status",
]


def create_manual_review(run_dir: Path) -> Path:
    findings_path = run_dir / "normalized_findings.json"
    if not findings_path.exists():
        raise FileNotFoundError(f"Normalized findings not found: {findings_path}")
    findings = read_json(findings_path)
    if not isinstance(findings, list):
        raise ValueError(f"Expected list in {findings_path}")

    review_path = run_dir / "manual_review.csv"
    existing = _existing_manual_rows(review_path)
    duplicate_groups = find_duplicate_groups(findings)

    rows: list[dict[str, Any]] = []
    for finding in findings:
        finding_id = finding.get("finding_id", "")
        old = existing.get(finding_id, {})
        row = dict(finding)
        row["possible_duplicate_group"] = duplicate_groups.get(finding_id, "")
        row["manual_label"] = old.get("manual_label", "")
        row["manual_notes"] = old.get("manual_notes", "")
        row["final_status"] = old.get("final_status", "")
        rows.append(row)
    write_csv(review_path, rows, MANUAL_REVIEW_FIELDS)
    return review_path


def _existing_manual_rows(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    return {row.get("finding_id", ""): row for row in read_csv(path) if row.get("finding_id")}

