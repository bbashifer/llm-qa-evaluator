from __future__ import annotations

import html
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .content_loader import source_summary_markdown
from .dedupe import duplicate_summary
from .manual_review import MANUAL_LABEL_OPTIONS
from .utils import clean_display_text, ensure_dir, md_escape_table, read_csv, read_json, write_text


def generate_report(run_dir: Path, manual_review_path: Path, reports_dir: Path) -> tuple[Path, Path]:
    if not manual_review_path.exists():
        raise FileNotFoundError(f"Manual review CSV not found: {manual_review_path}")
    metadata = _load_metadata(run_dir)
    findings = _load_findings(run_dir)
    manual_rows = read_csv(manual_review_path)
    ensure_dir(reports_dir)

    run_id = run_dir.name
    markdown = _render_markdown_report(run_id, metadata, findings, manual_rows)
    markdown_path = reports_dir / f"{run_id}_model_comparison.md"
    html_path = reports_dir / f"{run_id}_model_comparison.html"
    write_text(markdown_path, markdown)
    write_text(html_path, _markdown_as_basic_html(markdown, title=f"{run_id} model comparison"))
    return markdown_path, html_path


def generate_sanitized_portfolio_report(run_dir: Path, manual_review_path: Path, output_dir: Path) -> tuple[Path, Path]:
    if not manual_review_path.exists():
        raise FileNotFoundError(f"Manual review CSV not found: {manual_review_path}")
    metadata = _load_metadata(run_dir)
    findings = _load_findings(run_dir)
    manual_rows = read_csv(manual_review_path)
    ensure_dir(output_dir)

    run_id = run_dir.name
    markdown = _render_sanitized_markdown_report(run_id, metadata, findings, manual_rows)
    markdown_path = output_dir / "model_comparison_sanitized.md"
    html_path = output_dir / "model_comparison_sanitized.html"
    write_text(markdown_path, markdown)
    write_text(html_path, _markdown_as_basic_html(markdown, title="Sanitized model comparison"))
    return markdown_path, html_path


def _load_metadata(run_dir: Path) -> dict[str, Any]:
    source_summary_path = run_dir / "source_summary.json"
    if source_summary_path.exists():
        data = read_json(source_summary_path)
        if isinstance(data, dict):
            return data
    return {}


def _load_findings(run_dir: Path) -> list[dict[str, Any]]:
    findings_path = run_dir / "normalized_findings.json"
    if not findings_path.exists():
        return []
    findings = read_json(findings_path)
    return findings if isinstance(findings, list) else []


def _render_markdown_report(
    run_id: str,
    metadata: dict[str, Any],
    findings: list[dict[str, Any]],
    manual_rows: list[dict[str, str]],
) -> str:
    summary = metadata.get("summary", {}) if isinstance(metadata.get("summary", {}), dict) else {}
    models = sorted({row.get("model", "") for row in manual_rows if row.get("model")})
    prompts = sorted({row.get("prompt_id", "") for row in manual_rows if row.get("prompt_id")})
    label_counts_by_model = _label_counts_by_model(manual_rows)
    finding_counts = Counter(finding.get("model", "") for finding in findings)
    duplicate_groups = duplicate_summary([{k: str(v) for k, v in item.items()} for item in findings])

    lines = [
        f"# Model Comparison Report: {run_id}",
        "",
        "## Source Folder Summary",
        "",
        source_summary_markdown(summary) if summary else "Source summary was not available.",
        "",
        "## Models Tested",
        "",
    ]
    lines.extend(f"- {model}" for model in models or ["No models found in manual review."])
    lines.extend(["", "## Prompts Used", ""])
    lines.extend(f"- {prompt}" for prompt in prompts or ["No prompts found in manual review."])
    lines.extend(["", "## Model Results", ""])
    lines.extend(_stats_table(models, finding_counts, label_counts_by_model))
    lines.extend(["", "## Manual Label Summary", ""])
    total_labels = Counter(row.get("manual_label", "") or "unlabeled" for row in manual_rows)
    for label in [*MANUAL_LABEL_OPTIONS, "unlabeled"]:
        if total_labels.get(label, 0):
            lines.append(f"- {label}: {total_labels[label]}")

    lines.extend(["", "## Duplicate Candidates", ""])
    if duplicate_groups:
        for group, ids in duplicate_groups.items():
            lines.append(f"- {group}: {', '.join(ids)}")
    else:
        lines.append("- No automatic duplicate groups detected.")

    lines.extend(["", "## Examples", ""])
    lines.extend(_example_section("Valid issue example", manual_rows, "valid_issue"))
    lines.extend(_example_section("False positive example", manual_rows, "false_positive"))

    lines.extend(["", "## Usefulness Notes", ""])
    lines.append(_most_useful_note(models, label_counts_by_model))
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            "- Do not overgeneralize from one course page or one assessment sample.",
            "- Model outputs are QA leads, not final defects.",
            "- All final findings require manual validation against the source and, when relevant, by executing the code or checking the live learning environment.",
            "",
            "## Conclusion",
            "",
            "LLMs were used as a secondary QA aid to surface candidate issues across the same source material. Final issue status depends on manual QA validation, deduplication, and evidence review.",
            "",
        ]
    )
    return "\n".join(lines)


def _render_sanitized_markdown_report(
    run_id: str,
    metadata: dict[str, Any],
    findings: list[dict[str, Any]],
    manual_rows: list[dict[str, str]],
) -> str:
    summary = metadata.get("summary", {}) if isinstance(metadata.get("summary", {}), dict) else {}
    models = sorted({row.get("model", "") for row in manual_rows if row.get("model")})
    prompts = sorted({row.get("prompt_id", "") for row in manual_rows if row.get("prompt_id")})
    label_counts_by_model = _label_counts_by_model(manual_rows)
    finding_counts = Counter(finding.get("model", "") for finding in findings)
    total_labels = Counter(row.get("manual_label", "") or "unlabeled" for row in manual_rows)
    categories = Counter(row.get("category", "") or "unknown" for row in manual_rows)
    issue_types = Counter(row.get("issue_type", "") or "unknown" for row in manual_rows)

    lines = [
        "# Sanitized Model Comparison Case Study Artifact",
        "",
        "This artifact summarizes an AI-assisted QA evaluation run without including the source course page, raw prompts, raw model responses, API keys, screenshots, or client-specific content.",
        "",
        "## Evaluation Scope",
        "",
        f"- Run ID: `{run_id}`",
        f"- Context mode: {summary.get('context_mode', 'single_page')}",
        f"- Source pages in local input folder: {len(summary.get('content_pages', []))}",
        f"- Assessment configs in local input folder: {len(summary.get('assessments', []))}",
        f"- Selected page name: [redacted]",
        f"- Selected page source path: [redacted]",
        "",
        "## Models Tested",
        "",
    ]
    lines.extend(f"- {model}" for model in models or ["No models found in manual review."])
    lines.extend(["", "## Prompt Families Used", ""])
    lines.extend(f"- {prompt}" for prompt in prompts or ["No prompts found in manual review."])
    lines.extend(["", "## Model Results After Manual Validation", ""])
    lines.extend(_stats_table(models, finding_counts, label_counts_by_model))
    lines.extend(["", "## Manual Label Summary", ""])
    for label in [*MANUAL_LABEL_OPTIONS, "unlabeled"]:
        if total_labels.get(label, 0):
            lines.append(f"- {label}: {total_labels[label]}")

    lines.extend(["", "## Finding Categories", ""])
    for category, count in categories.most_common():
        lines.append(f"- {category}: {count}")

    lines.extend(["", "## Issue Types", ""])
    for issue_type, count in issue_types.most_common():
        lines.append(f"- {issue_type}: {count}")

    lines.extend(["", "## Sanitized Examples", ""])
    lines.extend(_sanitized_example_section("Valid issue example", manual_rows, "valid_issue"))
    lines.extend(_sanitized_example_section("False positive example", manual_rows, "false_positive"))

    lines.extend(["", "## QA Interpretation", ""])
    lines.append(_most_useful_note(models, label_counts_by_model))
    lines.extend(
        [
            "",
            "The run demonstrates why LLM findings should be treated as candidate QA leads. In this sample, multiple findings were useful, but false positives were common and several items required manual verification.",
            "",
            "## Confidentiality Notes",
            "",
            "- The source course folder is intentionally excluded from git.",
            "- Raw model requests and responses are intentionally excluded because they may contain copied course page text.",
            "- Generated run folders and full reports remain local-only by default.",
            "- This sanitized artifact keeps aggregate counts and high-level issue summaries only.",
            "",
            "## Conclusion",
            "",
            "LLMs were useful as a secondary QA aid for surfacing candidate issues, but final QA decisions required manual review, evidence checking, and context-aware judgment.",
            "",
        ]
    )
    return "\n".join(lines)


def _stats_table(
    models: list[str],
    finding_counts: Counter[str],
    label_counts_by_model: dict[str, Counter[str]],
) -> list[str]:
    lines = [
        "| Model | Findings | Valid issues | False positives | Useful suggestions | Duplicates | Too generic | Needs verification |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model in models:
        labels = label_counts_by_model.get(model, Counter())
        lines.append(
            "| "
            + " | ".join(
                [
                    md_escape_table(model),
                    str(finding_counts.get(model, 0)),
                    str(labels.get("valid_issue", 0)),
                    str(labels.get("false_positive", 0)),
                    str(labels.get("useful_suggestion", 0)),
                    str(labels.get("duplicate", 0)),
                    str(labels.get("too_generic", 0)),
                    str(labels.get("needs_manual_verification", 0)),
                ]
            )
            + " |"
        )
    if not models:
        lines.append("| No model data | 0 | 0 | 0 | 0 | 0 | 0 | 0 |")
    return lines


def _label_counts_by_model(rows: list[dict[str, str]]) -> dict[str, Counter[str]]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        model = row.get("model", "")
        label = row.get("manual_label", "") or "unlabeled"
        counts[model][label] += 1
    return counts


def _example_section(title: str, rows: list[dict[str, str]], label: str) -> list[str]:
    match = next((row for row in rows if row.get("manual_label") == label), None)
    lines = [f"### {title}", ""]
    if not match:
        return lines + [f"No `{label}` example was present in the manual review file.", ""]
    lines.extend(
        [
            f"- Finding ID: {_clean(match.get('finding_id', ''))}",
            f"- Model: {_clean(match.get('model', ''))}",
            f"- Prompt: {_clean(match.get('prompt_id', ''))}",
            f"- Title: {_clean(match.get('title', ''))}",
            f"- Location: {_clean(match.get('location', ''))}",
            f"- Evidence: {_clean(match.get('evidence_from_source', ''))}",
            f"- Recommendation: {_clean(match.get('recommendation', ''))}",
            f"- Manual notes: {_clean(match.get('manual_notes', ''))}",
            "",
        ]
    )
    return lines


def _sanitized_example_section(title: str, rows: list[dict[str, str]], label: str) -> list[str]:
    match = next((row for row in rows if row.get("manual_label") == label), None)
    lines = [f"### {title}", ""]
    if not match:
        return lines + [f"No `{label}` example was present in the manual review file.", ""]
    lines.extend(
        [
            f"- Model: {_clean(match.get('model', ''))}",
            f"- Prompt: {_clean(match.get('prompt_id', ''))}",
            f"- Category: {_clean(match.get('category', ''))}",
            f"- Issue type: {_clean(match.get('issue_type', ''))}",
            f"- Severity: {_clean(match.get('severity', ''))}",
            f"- Sanitized summary: {_sanitize_title(match.get('title', ''))}",
            f"- Manual label: {_clean(match.get('manual_label', ''))}",
            f"- Manual decision note: {_sanitize_manual_note(match.get('manual_notes', ''))}",
            "",
        ]
    )
    return lines


def _most_useful_note(models: list[str], label_counts_by_model: dict[str, Counter[str]]) -> str:
    if not models:
        return "No model usefulness conclusion is available because the manual review has no model rows."
    scored = []
    for model in models:
        labels = label_counts_by_model.get(model, Counter())
        valid = labels.get("valid_issue", 0)
        useful = labels.get("useful_suggestion", 0)
        false_positive = labels.get("false_positive", 0)
        too_generic = labels.get("too_generic", 0)
        score = valid * 2 + useful - false_positive - too_generic
        scored.append((score, valid, -false_positive, model))
    best = sorted(scored, reverse=True)[0]
    if best[0] <= 0:
        return "Manual labels do not yet show a clearly useful model for this sample. Add more labels or test more pages before drawing conclusions."
    return f"For this specific sample, `{best[3]}` appears most useful by a simple manual-label score that rewards valid issues and useful suggestions while penalizing false positives and generic findings."


def _clean(value: Any) -> str:
    return clean_display_text(value)


def _sanitize_title(value: Any) -> str:
    text = _clean(value)
    replacements = {
        "population/temperature data": "example data",
        "population/temperature": "example data",
        "population": "example metric",
        "temperature": "example metric",
        "Before": "example visual",
        "“Before”": "example visual",
        "”": "",
        "“": "",
        "Geopandas": "library",
        "Codio": "platform",
        "enhancepage.ipynb": "linked notebook",
        "matplotlib.patches": "missing import",
        "hands-on assignment": "future assignment reference",
    }
    for source, replacement in replacements.items():
        text = text.replace(source, replacement)
    text = clean_display_text(text)
    return text


def _sanitize_manual_note(value: Any) -> str:
    text = _clean(value)
    text = clean_display_text(text)
    text = text.replace("“", "").replace("”", "")
    if not text:
        return "Manual validation completed."
    if len(text) > 160:
        text = text[:157].rstrip() + "..."
    return text


def _markdown_as_basic_html(markdown: str, title: str) -> str:
    escaped = html.escape(markdown)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; line-height: 1.45; color: #1f2937; }}
    pre {{ white-space: pre-wrap; word-wrap: break-word; background: #f8fafc; padding: 20px; border: 1px solid #e5e7eb; }}
  </style>
</head>
<body>
  <pre>{escaped}</pre>
</body>
</html>
"""
