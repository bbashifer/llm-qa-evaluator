from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .content_loader import build_review_context, inspect_input, print_inspection
from .manual_review import create_manual_review
from .prompt_runner import load_model_config, load_prompt_config, run_prompts
from .report_generator import generate_report, generate_sanitized_portfolio_report
from .utils import ensure_dir, make_run_id, read_json, utc_now_iso, write_json


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            return cmd_inspect(args)
        if args.command == "build-context":
            return cmd_build_context(args)
        if args.command == "run":
            return cmd_run(args)
        if args.command == "create-review":
            return cmd_create_review(args)
        if args.command == "report":
            return cmd_report(args)
        if args.command == "export-sanitized":
            return cmd_export_sanitized(args)
    except Exception as exc:  # noqa: BLE001 - CLI should show concise user-facing errors.
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    parser.print_help()
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local tool for comparing LLM QA review outputs.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Inspect the input assessment folder.")
    inspect_parser.add_argument("--input", default="inputassessment", help="Input folder to inspect.")
    inspect_parser.add_argument("--json", action="store_true", help="Print JSON instead of a readable summary.")

    context_parser = subparsers.add_parser("build-context", help="Build review_context.md without running models.")
    context_parser.add_argument("--input", default="inputassessment")
    context_parser.add_argument("--run-id", default=None)
    context_parser.add_argument("--max-context-chars", type=int, default=120_000)
    context_parser.add_argument("--page-slug", default=None, help="Build context for one course page by slug.")
    context_parser.add_argument("--page-title", default=None, help="Build context for one course page by title or title fragment.")

    run_parser = subparsers.add_parser("run", help="Run prompts against OpenRouter models.")
    run_parser.add_argument("--input", default="inputassessment")
    run_parser.add_argument("--models", default="config/models.yaml")
    run_parser.add_argument("--prompts", default="config/prompts.yaml")
    run_parser.add_argument("--run-id", default=None)
    run_parser.add_argument("--dry-run", action="store_true", help="Print and save requests without API calls. No API key required.")
    run_parser.add_argument("--temperature", type=float, default=None)
    run_parser.add_argument("--max-tokens", type=int, default=None)
    run_parser.add_argument("--max-context-chars", type=int, default=120_000)
    run_parser.add_argument("--page-slug", default=None, help="Run against one course page by slug.")
    run_parser.add_argument("--page-title", default=None, help="Run against one course page by title or title fragment.")
    run_parser.add_argument("--only-model", action="append", dest="only_models", help="Run only this model ID or label. Repeatable.")
    run_parser.add_argument("--only-prompt", action="append", dest="only_prompts", help="Run only this prompt ID. Repeatable.")

    review_parser = subparsers.add_parser("create-review", help="Create or refresh manual_review.csv for a run.")
    review_parser.add_argument("--run-id", required=True)

    report_parser = subparsers.add_parser("report", help="Generate final comparison report from manual review CSV.")
    report_parser.add_argument("--run-id", required=True)
    report_parser.add_argument("--manual-review", default=None)
    report_parser.add_argument("--reports-dir", default="reports")

    sanitized_parser = subparsers.add_parser("export-sanitized", help="Generate a portfolio-safe sanitized report.")
    sanitized_parser.add_argument("--run-id", required=True)
    sanitized_parser.add_argument("--manual-review", default=None)
    sanitized_parser.add_argument("--output-dir", default="portfolio_sample")
    return parser


def cmd_inspect(args: argparse.Namespace) -> int:
    summary = inspect_input(Path(args.input))
    if args.json:
        import json

        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(print_inspection(summary))
    return 0


def cmd_build_context(args: argparse.Namespace) -> int:
    run_id = args.run_id or make_run_id()
    run_dir = ensure_dir(Path("runs") / run_id)
    context = build_review_context(
        Path(args.input),
        run_dir,
        run_id,
        args.max_context_chars,
        page_slug=args.page_slug,
        page_title=args.page_title,
    )
    _write_run_metadata(run_dir, run_id, args.input, [], [], dry_run=True)
    print(f"Built context: {context.context_path}")
    if len(context.chunk_paths) > 1:
        print(f"Created {len(context.chunk_paths)} chunks in {context.chunk_paths[0].parent}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    run_id = args.run_id or make_run_id()
    run_dir = ensure_dir(Path("runs") / run_id)
    context = build_review_context(
        Path(args.input),
        run_dir,
        run_id,
        args.max_context_chars,
        page_slug=args.page_slug,
        page_title=args.page_title,
    )
    _, models = load_model_config(Path(args.models), args.only_models)
    prompts = load_prompt_config(Path(args.prompts), args.only_prompts)
    _write_run_metadata(run_dir, run_id, args.input, models, prompts, dry_run=args.dry_run)
    findings = run_prompts(
        review_context=context,
        models_path=Path(args.models),
        prompts_path=Path(args.prompts),
        dry_run=args.dry_run,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        only_models=args.only_models,
        only_prompts=args.only_prompts,
    )
    if args.dry_run:
        print(f"Dry run complete: {run_dir}")
    else:
        print(f"Run complete: {run_dir}")
        print(f"Normalized findings: {len(findings)}")
        review_path = create_manual_review(run_dir)
        print(f"Manual review CSV: {review_path}")
    return 0


def cmd_create_review(args: argparse.Namespace) -> int:
    run_dir = Path("runs") / args.run_id
    review_path = create_manual_review(run_dir)
    print(f"Manual review CSV: {review_path}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path("runs") / args.run_id
    manual_review = Path(args.manual_review) if args.manual_review else run_dir / "manual_review.csv"
    markdown_path, html_path = generate_report(run_dir, manual_review, Path(args.reports_dir))
    print(f"Markdown report: {markdown_path}")
    print(f"HTML report: {html_path}")
    return 0


def cmd_export_sanitized(args: argparse.Namespace) -> int:
    run_dir = Path("runs") / args.run_id
    manual_review = Path(args.manual_review) if args.manual_review else run_dir / "manual_review.csv"
    markdown_path, html_path = generate_sanitized_portfolio_report(run_dir, manual_review, Path(args.output_dir))
    print(f"Sanitized Markdown report: {markdown_path}")
    print(f"Sanitized HTML report: {html_path}")
    return 0


def _write_run_metadata(
    run_dir: Path,
    run_id: str,
    input_path: str,
    models: list[dict],
    prompts: list[dict],
    dry_run: bool,
) -> None:
    source_summary_path = run_dir / "source_summary.json"
    source_data = read_json(source_summary_path) if source_summary_path.exists() else {}
    data = {
        "run_id": run_id,
        "created_at": utc_now_iso(),
        "input_path": input_path,
        "dry_run": dry_run,
        "models": [{"id": item.get("id"), "label": item.get("label", "")} for item in models],
        "prompts": [{"id": item.get("id"), "name": item.get("name", "")} for item in prompts],
        "source_summary": source_data,
    }
    write_json(run_dir / "run_metadata.json", data)


if __name__ == "__main__":
    raise SystemExit(main())
