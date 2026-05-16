from __future__ import annotations

import csv
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .utils import ensure_dir, read_json, read_text, rel_path, truncate, write_json, write_text


TEXT_EXTENSIONS = {".md", ".txt", ".csv", ".json", ".ipynb", ".html", ".settings"}
BINARY_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".shp", ".shx", ".dbf"}
ASSESSMENT_PATTERN = re.compile(r"\{Check It!\|assessment\}\(([^)]+)\)")
IMAGE_PATTERN = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class ReviewContext:
    run_id: str
    run_dir: Path
    context_path: Path
    chunk_paths: list[Path]
    summary: dict[str, Any]
    context_text: str
    page_metadata_text: str = ""


def inspect_input(input_dir: Path) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    if not input_dir.exists():
        raise FileNotFoundError(f"Input folder does not exist: {input_dir}")
    if not input_dir.is_dir():
        raise NotADirectoryError(f"Input path is not a folder: {input_dir}")

    files = [p for p in input_dir.rglob("*") if p.is_file()]
    extension_counts: dict[str, int] = {}
    total_bytes = 0
    for path in files:
        ext = path.suffix.lower() or "<no extension>"
        extension_counts[ext] = extension_counts.get(ext, 0) + 1
        total_bytes += path.stat().st_size

    guides_dir = input_dir / ".guides"
    content_dir = guides_dir / "content"
    assessments_dir = guides_dir / "assessments"
    image_dir = guides_dir / "img"

    content_pages = _collect_content_pages(input_dir)
    assessments = _collect_assessments(input_dir)
    notebooks = [rel_path(p, input_dir) for p in sorted(input_dir.glob("*.ipynb"))]
    checkpoint_count = len(list((input_dir / ".ipynb_checkpoints").glob("*.ipynb"))) if (input_dir / ".ipynb_checkpoints").exists() else 0
    images = [_image_summary(p, input_dir) for p in sorted(list(image_dir.glob("*")) + list(input_dir.glob("*.png"))) if p.is_file()]
    csv_files = [_csv_summary(p, input_dir) for p in sorted(input_dir.rglob("*.csv"))]
    geodata_files = [rel_path(p, input_dir) for p in sorted((input_dir / "natural_earth").glob("*")) if p.is_file()] if (input_dir / "natural_earth").exists() else []

    useful_parts = [
        ".guides/content Markdown lesson pages in index order",
        ".guides/content JSON page metadata for titles, layout, and opened files",
        ".guides/assessments JSON for questions, answer keys, guidance, scoring, and linked files",
        "root notebooks source cells, especially non-empty exercise notebooks",
        "CSV headers/sample rows used by code examples",
        "image paths and alt text references from Markdown",
    ]
    excluded_or_summarized = [
        ".ipynb_checkpoints duplicate notebook checkpoints",
        "PNG binary image bytes; paths, sizes, and dimensions are summarized instead",
        "Natural Earth shapefile binary data; file inventory is summarized instead",
        ".settings boilerplate unless a specific setting becomes relevant",
        "large notebook output blobs and base64 images",
    ]

    estimated_review_chars = sum(page["length"] for page in content_pages) + sum(item["length"] for item in assessments)
    needs_chunking = estimated_review_chars > 100_000

    return {
        "input_dir": str(input_dir),
        "file_count": len(files),
        "total_bytes": total_bytes,
        "extension_counts": dict(sorted(extension_counts.items())),
        "has_codio_guides": guides_dir.exists(),
        "content_dir": rel_path(content_dir, input_dir) if content_dir.exists() else "",
        "assessment_dir": rel_path(assessments_dir, input_dir) if assessments_dir.exists() else "",
        "content_pages": content_pages,
        "assessments": assessments,
        "notebooks": notebooks,
        "checkpoint_notebooks_excluded": checkpoint_count,
        "csv_files": csv_files,
        "images": images,
        "geodata_files": geodata_files,
        "useful_for_llm_review": useful_parts,
        "excluded_or_summarized": excluded_or_summarized,
        "estimated_review_chars": estimated_review_chars,
        "needs_chunking": needs_chunking,
        "hidden_tests_detected": _detect_hidden_tests(input_dir),
    }


def build_review_context(
    input_dir: Path,
    run_dir: Path,
    run_id: str,
    max_context_chars: int = 120_000,
    page_slug: str | None = None,
    page_title: str | None = None,
) -> ReviewContext:
    input_dir = input_dir.resolve()
    run_dir = ensure_dir(run_dir)
    summary = inspect_input(input_dir)
    selected_page = _select_page(summary, page_slug=page_slug, page_title=page_title)
    if selected_page:
        summary["selected_page"] = selected_page
        summary["context_mode"] = "single_page"
    else:
        summary["context_mode"] = "full_course"
    context_text = _render_review_context(input_dir, summary)
    page_metadata_text = page_metadata_markdown(summary)

    context_path = run_dir / "review_context.md"
    write_text(context_path, context_text)

    chunk_paths: list[Path] = []
    if len(context_text) > max_context_chars:
        chunks_dir = ensure_dir(run_dir / "context_chunks")
        for index, chunk in enumerate(_chunk_markdown(context_text, max_context_chars), start=1):
            chunk_path = chunks_dir / f"chunk_{index:03d}.md"
            write_text(chunk_path, chunk)
            chunk_paths.append(chunk_path)
    else:
        chunk_paths.append(context_path)

    write_json(
        run_dir / "source_summary.json",
        {
            "run_id": run_id,
            "summary": summary,
            "context_path": str(context_path),
            "chunk_paths": [str(path) for path in chunk_paths],
        },
    )
    return ReviewContext(run_id, run_dir, context_path, chunk_paths, summary, context_text, page_metadata_text)


def source_summary_markdown(summary: dict[str, Any]) -> str:
    lines = [
        f"- Input folder: {summary.get('input_dir', '')}",
        f"- Context mode: {summary.get('context_mode', 'full_course')}",
        f"- Files: {summary.get('file_count', 0)}; total bytes: {summary.get('total_bytes', 0)}",
        f"- File types: {summary.get('extension_counts', {})}",
        f"- Course pages: {len(summary.get('content_pages', []))}",
        f"- Assessment files: {len(summary.get('assessments', []))}",
        f"- Notebooks: {len(summary.get('notebooks', []))}; checkpoints excluded: {summary.get('checkpoint_notebooks_excluded', 0)}",
        f"- CSV files: {len(summary.get('csv_files', []))}; images: {len(summary.get('images', []))}; geodata artifacts: {len(summary.get('geodata_files', []))}",
        f"- Estimated review chars: {summary.get('estimated_review_chars', 0)}; needs chunking: {summary.get('needs_chunking', False)}",
        f"- Hidden tests detected: {summary.get('hidden_tests_detected', []) or 'none'}",
    ]
    selected_page = summary.get("selected_page")
    if isinstance(selected_page, dict):
        lines.extend(
            [
                f"- Selected page: {selected_page.get('title', '')}",
                f"- Selected page slug: {selected_page.get('slug', '')}",
                f"- Selected page source: {selected_page.get('markdown_path', '')}",
            ]
        )
    return "\n".join(lines)


def page_metadata_markdown(summary: dict[str, Any]) -> str:
    selected_page = summary.get("selected_page")
    if not isinstance(selected_page, dict):
        return ""
    previous_page = selected_page.get("previous_page") or "none"
    next_page = selected_page.get("next_page") or "none"
    headings = selected_page.get("headings", [])
    lines = [
        "Page metadata for this review:",
        f"- Page name: {selected_page.get('title', '')}",
        f"- Page slug: {selected_page.get('slug', '')}",
        f"- Source file: {selected_page.get('markdown_path', '')}",
        f"- Metadata file: {selected_page.get('metadata_path', '') or 'none'}",
        f"- Layout: {selected_page.get('layout', '') or 'unknown'}",
        f"- Previous page in course order: {previous_page}",
        f"- Next page in course order: {next_page}",
        f"- Opened files: {', '.join(selected_page.get('opened_file_paths', [])) or 'none'}",
        f"- Assessment refs on this page: {', '.join(selected_page.get('assessment_refs', [])) or 'none'}",
        "- Headings:",
    ]
    if headings:
        lines.extend(f"  - {heading}" for heading in headings)
    else:
        lines.append("  - none")
    return "\n".join(lines)


def print_inspection(summary: dict[str, Any]) -> str:
    lines = [
        "Input inspection",
        "================",
        source_summary_markdown(summary),
        "",
        "Course page order:",
    ]
    for page in summary.get("content_pages", []):
        lines.append(f"- {page['title']} [slug: {page['slug']}] ({page['markdown_path']}, {page['length']} chars)")
    lines.append("")
    lines.append("Assessments:")
    for assessment in summary.get("assessments", []):
        lines.append(f"- {assessment['task_id']} ({assessment['type']}): {assessment['name']}")
    lines.append("")
    lines.append("Useful for LLM review:")
    lines.extend(f"- {item}" for item in summary.get("useful_for_llm_review", []))
    lines.append("")
    lines.append("Excluded or summarized:")
    lines.extend(f"- {item}" for item in summary.get("excluded_or_summarized", []))
    return "\n".join(lines)


def _collect_content_pages(input_dir: Path) -> list[dict[str, Any]]:
    content_dir = input_dir / ".guides" / "content"
    if not content_dir.exists():
        return []
    order = _read_content_order(content_dir)
    pages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for slug in order:
        page = _page_summary(content_dir, slug, input_dir)
        if page:
            seen.add(slug)
            pages.append(page)
    for md_path in sorted(content_dir.glob("*.md")):
        slug = md_path.stem
        if slug not in seen:
            page = _page_summary(content_dir, slug, input_dir)
            if page:
                pages.append(page)
    return pages


def _read_content_order(content_dir: Path) -> list[str]:
    index_path = content_dir / "index.json"
    if not index_path.exists():
        return []
    try:
        index = read_json(index_path)
        order = index.get("order", [])
        return [str(item) for item in order if item]
    except (json.JSONDecodeError, OSError):
        return []


def _page_summary(content_dir: Path, slug: str, input_dir: Path) -> dict[str, Any] | None:
    md_path = content_dir / f"{slug}.md"
    json_path = content_dir / f"{slug}.json"
    if not md_path.exists():
        return None
    meta: dict[str, Any] = {}
    if json_path.exists():
        try:
            raw_meta = read_json(json_path)
            if isinstance(raw_meta, dict):
                meta = raw_meta
        except (json.JSONDecodeError, OSError):
            meta = {}
    text = read_text(md_path)
    assessment_refs = ASSESSMENT_PATTERN.findall(text)
    headings = _extract_headings(text)
    image_refs = [{"alt_text": alt.strip(), "path": path.strip()} for alt, path in IMAGE_PATTERN.findall(text)]
    opened_files = [item for item in meta.get("files", []) if isinstance(item, dict)]
    return {
        "slug": slug,
        "title": meta.get("title") or slug,
        "markdown_path": rel_path(md_path, input_dir),
        "metadata_path": rel_path(json_path, input_dir) if json_path.exists() else "",
        "content_type": meta.get("contentType", "markdown"),
        "layout": meta.get("layout", ""),
        "opened_files": opened_files,
        "opened_file_paths": [item.get("path", "") for item in opened_files if item.get("path") and item.get("path") != "#tabs"],
        "assessment_refs": assessment_refs,
        "headings": headings,
        "image_refs": image_refs,
        "length": len(text),
    }


def _collect_assessments(input_dir: Path) -> list[dict[str, Any]]:
    assessments_dir = input_dir / ".guides" / "assessments"
    if not assessments_dir.exists():
        return []
    items = []
    for path in sorted(assessments_dir.glob("*.json")):
        try:
            data = read_json(path)
        except (json.JSONDecodeError, OSError):
            continue
        source = data.get("source", {}) if isinstance(data, dict) else {}
        items.append(
            {
                "path": rel_path(path, input_dir),
                "task_id": data.get("taskId", path.stem),
                "type": data.get("type", ""),
                "name": source.get("name", ""),
                "multiple_response": source.get("multipleResponse", ""),
                "points": source.get("points", ""),
                "linked_files": source.get("metadata", {}).get("files", []),
                "length": len(json.dumps(data, ensure_ascii=False)),
            }
        )
    return items


def _render_review_context(input_dir: Path, summary: dict[str, Any]) -> str:
    if summary.get("context_mode") == "single_page":
        return _render_single_page_review_context(input_dir, summary)

    lines: list[str] = [
        "# LLM QA Review Context",
        "",
        "## Source Folder Summary",
        "",
        source_summary_markdown(summary),
        "",
        "## Loading Decision",
        "",
        "Included fully: ordered Markdown lesson pages, assessment question JSON distilled into readable form, notebook source cells, and CSV sample data.",
        "",
        "Summarized only: images, binary geodata, checkpoints, settings boilerplate, large notebook output blobs.",
        "",
        "## Course Pages",
        "",
    ]
    for page in summary.get("content_pages", []):
        md_path = input_dir / page["markdown_path"]
        lines.extend(_render_page(input_dir, md_path, page))

    lines.extend(["", "## Assessments", ""])
    for assessment in summary.get("assessments", []):
        assessment_path = input_dir / assessment["path"]
        lines.extend(_render_assessment(input_dir, assessment_path))

    lines.extend(["", "## Notebook Source Cells", ""])
    for notebook in summary.get("notebooks", []):
        lines.extend(_render_notebook(input_dir, input_dir / notebook))

    lines.extend(["", "## CSV Data Samples", ""])
    for csv_info in summary.get("csv_files", []):
        lines.extend(_render_csv(input_dir, input_dir / csv_info["path"]))

    lines.extend(["", "## Visual And Data Artifacts", ""])
    lines.append("Images are not embedded in the prompt. Use Markdown alt text and this inventory to check image/output consistency.")
    for image in summary.get("images", []):
        size = f"{image.get('width', '?')}x{image.get('height', '?')}" if image.get("width") else "unknown dimensions"
        lines.append(f"- {image['path']} ({image['bytes']} bytes, {size})")
    if summary.get("geodata_files"):
        lines.append("")
        lines.append("Natural Earth geodata files are summarized as input artifacts:")
        for path in summary.get("geodata_files", []):
            lines.append(f"- {path}")
    return "\n".join(lines).rstrip() + "\n"


def _render_single_page_review_context(input_dir: Path, summary: dict[str, Any]) -> str:
    selected_page = summary.get("selected_page")
    if not isinstance(selected_page, dict):
        raise ValueError("Single-page context requested but no page was selected.")

    lines: list[str] = [
        "# LLM QA Review Context",
        "",
        "## Source Folder Summary",
        "",
        source_summary_markdown(summary),
        "",
        "## Selected Page Metadata",
        "",
        page_metadata_markdown(summary),
        "",
        "## Loading Decision",
        "",
        "Included fully: selected Markdown page, page metadata, referenced assessments, opened notebook source cells, CSV sample data, and visual artifact inventory.",
        "",
        "Summarized only: image binaries, binary geodata, checkpoint notebooks, settings boilerplate, and large notebook output blobs.",
        "",
        "## Course Order Context",
        "",
    ]
    for page in summary.get("content_pages", []):
        marker = " <-- selected" if page.get("slug") == selected_page.get("slug") else ""
        lines.append(f"- {page.get('title', '')} [{page.get('slug', '')}]{marker}")

    lines.extend(["", "## Page Under Review", ""])
    lines.extend(_render_page(input_dir, input_dir / selected_page["markdown_path"], selected_page))

    assessment_refs = set(selected_page.get("assessment_refs", []))
    linked_assessments = [
        assessment
        for assessment in summary.get("assessments", [])
        if assessment.get("task_id") in assessment_refs
    ]
    if linked_assessments:
        lines.extend(["", "## Assessments Referenced By This Page", ""])
        for assessment in linked_assessments:
            lines.extend(_render_assessment(input_dir, input_dir / assessment["path"]))

    opened_notebooks = {
        path
        for path in selected_page.get("opened_file_paths", [])
        if isinstance(path, str) and path.lower().endswith(".ipynb")
    }
    assessment_notebooks = {
        linked_file
        for assessment in linked_assessments
        for linked_file in assessment.get("linked_files", [])
        if isinstance(linked_file, str) and linked_file.lower().endswith(".ipynb")
    }
    notebooks = sorted(opened_notebooks | assessment_notebooks)
    if notebooks:
        lines.extend(["", "## Notebook Source Cells Linked To This Page", ""])
        for notebook in notebooks:
            path = input_dir / notebook
            if path.exists():
                lines.extend(_render_notebook(input_dir, path))
            else:
                lines.extend([f"### {notebook}", "", "Linked notebook not found.", ""])

    lines.extend(["", "## CSV Data Samples", ""])
    for csv_info in summary.get("csv_files", []):
        lines.extend(_render_csv(input_dir, input_dir / csv_info["path"]))

    lines.extend(["", "## Visual And Data Artifacts", ""])
    lines.append("Images are not embedded in the prompt. Evaluate only supplied alt text, nearby text, file paths, dimensions, and artifact summaries.")
    referenced_image_paths = {image.get("path") for image in selected_page.get("image_refs", [])}
    for image in summary.get("images", []):
        image_path = image.get("path", "")
        referenced = _image_is_referenced(image_path, referenced_image_paths)
        if referenced or not referenced_image_paths:
            size = f"{image.get('width', '?')}x{image.get('height', '?')}" if image.get("width") else "unknown dimensions"
            lines.append(f"- {image_path} ({image['bytes']} bytes, {size})")
    if selected_page.get("image_refs"):
        lines.extend(["", "Image references from Markdown:"])
        for image_ref in selected_page["image_refs"]:
            lines.append(f"- path: {image_ref.get('path', '')}; alt text: {image_ref.get('alt_text', '') or '[empty]'}")

    if summary.get("geodata_files"):
        lines.append("")
        lines.append("Natural Earth geodata files are summarized as input artifacts:")
        for path in summary.get("geodata_files", []):
            lines.append(f"- {path}")
    return "\n".join(lines).rstrip() + "\n"


def _render_page(input_dir: Path, md_path: Path, page: dict[str, Any]) -> list[str]:
    opened = ", ".join(item.get("path", "") for item in page.get("opened_files", []) if item.get("path") and item.get("path") != "#tabs")
    lines = [
        f"### {page['title']}",
        "",
        f"- Source: `{rel_path(md_path, input_dir)}`",
        f"- Metadata: `{page.get('metadata_path', '')}`",
        f"- Layout: {page.get('layout', '') or 'unknown'}",
        f"- Opened files: {opened or 'none'}",
        f"- Assessment refs: {', '.join(page.get('assessment_refs', [])) or 'none'}",
        f"- Headings: {', '.join(page.get('headings', [])) or 'none'}",
        "",
        read_text(md_path).strip(),
        "",
    ]
    return lines


def _select_page(summary: dict[str, Any], page_slug: str | None, page_title: str | None) -> dict[str, Any] | None:
    if not page_slug and not page_title:
        return None
    pages = summary.get("content_pages", [])
    if page_slug:
        needle = page_slug.strip().lower()
        for index, page in enumerate(pages):
            if needle in {
                str(page.get("slug", "")).lower(),
                Path(str(page.get("markdown_path", ""))).stem.lower(),
                str(page.get("markdown_path", "")).lower(),
            }:
                return _with_neighbor_pages(dict(page), pages, index)
    if page_title:
        needle = page_title.strip().lower()
        for index, page in enumerate(pages):
            title = str(page.get("title", "")).lower()
            if needle == title or needle in title:
                return _with_neighbor_pages(dict(page), pages, index)
    available = ", ".join(f"{page.get('title')} [{page.get('slug')}]" for page in pages)
    raise ValueError(f"Could not find requested page. Available pages: {available}")


def _with_neighbor_pages(page: dict[str, Any], pages: list[dict[str, Any]], index: int) -> dict[str, Any]:
    if index > 0:
        page["previous_page"] = pages[index - 1].get("title", "")
    if index + 1 < len(pages):
        page["next_page"] = pages[index + 1].get("title", "")
    return page


def _extract_headings(markdown: str) -> list[str]:
    markdown_without_code = _remove_fenced_code_blocks(markdown)
    headings = []
    for hashes, text in HEADING_PATTERN.findall(markdown_without_code):
        headings.append(f"{hashes} {text.strip()}")
    return headings


def _remove_fenced_code_blocks(markdown: str) -> str:
    return re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)


def _image_is_referenced(image_path: str, references: set[str]) -> bool:
    normalized_image = image_path.replace("\\", "/").lower()
    for reference in references:
        normalized_ref = str(reference).replace("\\", "/").lower()
        if normalized_ref in normalized_image or normalized_image.endswith(normalized_ref):
            return True
    return False


def _render_assessment(input_dir: Path, path: Path) -> list[str]:
    try:
        data = read_json(path)
    except (json.JSONDecodeError, OSError) as exc:
        return [f"### {rel_path(path, input_dir)}", "", f"Could not parse assessment JSON: {exc}", ""]
    source = data.get("source", {}) if isinstance(data, dict) else {}
    lines = [
        f"### {data.get('taskId', path.stem)}",
        "",
        f"- Source: `{rel_path(path, input_dir)}`",
        f"- Type: {data.get('type', '')}",
        f"- Name: {source.get('name', '')}",
        f"- Points: {source.get('points', '')}",
        f"- Multiple response: {source.get('multipleResponse', '')}",
        f"- Linked files: {source.get('metadata', {}).get('files', [])}",
        f"- Bloom level: {source.get('bloomsObjectiveLevel', '')}",
        f"- Learning objectives: {source.get('learningObjectives', '')}",
        "",
        "Instructions:",
        "",
        source.get("instructions", "").strip(),
        "",
    ]
    if source.get("answers"):
        lines.append("Answers:")
        for answer in source.get("answers", []):
            correct = "correct" if answer.get("correct") else "incorrect"
            lines.append(f"- [{correct}] {answer.get('answer', '')}")
        lines.append("")
    if source.get("text"):
        lines.extend(["Fill-in-the-blanks text:", "", source.get("text", "").strip(), ""])
    if source.get("distractors"):
        lines.extend(["Distractors:", "", source.get("distractors", "").strip(), ""])
    if source.get("guidance"):
        lines.extend(["Guidance/rationale:", "", source.get("guidance", "").strip(), ""])
    return lines


def _render_notebook(input_dir: Path, path: Path) -> list[str]:
    try:
        notebook = read_json(path)
    except (json.JSONDecodeError, OSError) as exc:
        return [f"### {rel_path(path, input_dir)}", "", f"Could not parse notebook: {exc}", ""]
    cells = notebook.get("cells", []) if isinstance(notebook, dict) else []
    lines = [f"### {rel_path(path, input_dir)}", "", f"- Cells: {len(cells)}", ""]
    if not cells:
        return lines
    for index, cell in enumerate(cells, start=1):
        cell_type = cell.get("cell_type", "unknown")
        source = "".join(cell.get("source", [])) if isinstance(cell.get("source", []), list) else str(cell.get("source", ""))
        outputs = cell.get("outputs", []) if isinstance(cell.get("outputs", []), list) else []
        if not source.strip() and not outputs:
            lines.append(f"#### Cell {index} ({cell_type})")
            lines.append("")
            lines.append("[empty]")
            lines.append("")
            continue
        lines.append(f"#### Cell {index} ({cell_type})")
        lines.append("")
        if source.strip():
            lang = "python" if cell_type == "code" else "markdown"
            lines.append(f"```{lang}")
            lines.append(truncate(source.rstrip(), 4000))
            lines.append("```")
        if outputs:
            lines.append("")
            lines.append(f"Outputs summarized: {len(outputs)} output object(s).")
            for output in outputs[:3]:
                output_text = _notebook_output_text(output)
                if output_text:
                    lines.append("")
                    lines.append("```text")
                    lines.append(truncate(output_text.strip(), 1200))
                    lines.append("```")
                data = output.get("data", {}) if isinstance(output, dict) else {}
                if isinstance(data, dict):
                    data_keys = ", ".join(data.keys())
                    if data_keys:
                        lines.append(f"Output data keys: {data_keys}")
        lines.append("")
    return lines


def _notebook_output_text(output: dict[str, Any]) -> str:
    chunks: list[str] = []
    text = output.get("text")
    if isinstance(text, list):
        chunks.append("".join(text))
    elif isinstance(text, str):
        chunks.append(text)
    data = output.get("data", {})
    if isinstance(data, dict):
        plain = data.get("text/plain")
        if isinstance(plain, list):
            chunks.append("".join(plain))
        elif isinstance(plain, str):
            chunks.append(plain)
    return "\n".join(chunk for chunk in chunks if chunk)


def _render_csv(input_dir: Path, path: Path) -> list[str]:
    lines = [f"### {rel_path(path, input_dir)}", ""]
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            rows = list(csv.reader(handle))
    except OSError as exc:
        return lines + [f"Could not read CSV: {exc}", ""]
    if not rows:
        return lines + ["[empty CSV]", ""]
    sample = rows[:21]
    lines.append("```csv")
    lines.extend(",".join(row) for row in sample)
    if len(rows) > len(sample):
        lines.append(f"... [{len(rows) - len(sample)} more rows omitted]")
    lines.append("```")
    lines.append("")
    return lines


def _csv_summary(path: Path, input_dir: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
            reader = csv.reader(handle)
            rows = list(reader)
    except OSError:
        rows = []
    return {
        "path": rel_path(path, input_dir),
        "bytes": path.stat().st_size,
        "rows": max(0, len(rows) - 1) if rows else 0,
        "columns": rows[0] if rows else [],
    }


def _image_summary(path: Path, input_dir: Path) -> dict[str, Any]:
    width, height = _png_dimensions(path) if path.suffix.lower() == ".png" else (None, None)
    return {
        "path": rel_path(path, input_dir),
        "bytes": path.stat().st_size,
        "width": width,
        "height": height,
    }


def _png_dimensions(path: Path) -> tuple[int | None, int | None]:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
        if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
            width, height = struct.unpack(">II", header[16:24])
            return width, height
    except OSError:
        pass
    return None, None


def _detect_hidden_tests(input_dir: Path) -> list[str]:
    patterns = ("hidden", "test", "spec", "grader", "solution")
    matches = []
    for path in input_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = rel_path(path, input_dir).lower()
        if ".ipynb_checkpoints" in rel:
            continue
        if any(pattern in rel for pattern in patterns):
            matches.append(rel_path(path, input_dir))
    return matches


def _chunk_markdown(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    sections = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    chunks: list[str] = []
    current = ""
    for section in sections:
        if not section:
            continue
        if current and len(current) + len(section) > max_chars:
            chunks.append(current.rstrip() + "\n")
            current = section
        else:
            current += section
        while len(current) > max_chars:
            chunks.append(current[:max_chars].rstrip() + "\n")
            current = current[max_chars:]
    if current.strip():
        chunks.append(current.rstrip() + "\n")
    return chunks
