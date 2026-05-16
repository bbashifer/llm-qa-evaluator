from __future__ import annotations

from pathlib import Path
from typing import Any

from .content_loader import ReviewContext, source_summary_markdown
from .finding_normalizer import NORMALIZED_FIELDS, normalize_findings
from .openrouter_client import OpenRouterClient
from .response_parser import parse_findings
from .utils import ensure_dir, load_yaml, read_text, safe_filename, utc_now_iso, write_csv, write_json, write_text


def load_model_config(path: Path, only_models: list[str] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = load_yaml(path)
    defaults = data.get("defaults", {})
    models = data.get("models", [])
    if not isinstance(models, list):
        raise ValueError(f"Expected models list in {path}")
    enabled_models = []
    only = set(only_models or [])
    for model in models:
        if not isinstance(model, dict):
            continue
        model_id = str(model.get("id", "")).strip()
        if not model_id:
            continue
        if only and model_id not in only and model.get("label") not in only:
            continue
        if model.get("enabled", True):
            merged = dict(defaults)
            merged.update(model)
            enabled_models.append(merged)
    return defaults, enabled_models


def load_prompt_config(path: Path, only_prompts: list[str] | None = None) -> list[dict[str, Any]]:
    data = load_yaml(path)
    prompts = data.get("prompts", [])
    if not isinstance(prompts, list):
        raise ValueError(f"Expected prompts list in {path}")
    enabled_prompts = []
    only = set(only_prompts or [])
    for prompt in prompts:
        if not isinstance(prompt, dict):
            continue
        prompt_id = str(prompt.get("id", "")).strip()
        if not prompt_id:
            continue
        if only and prompt_id not in only:
            continue
        if prompt.get("enabled", True):
            enabled_prompts.append(prompt)
    return enabled_prompts


def run_prompts(
    review_context: ReviewContext,
    models_path: Path,
    prompts_path: Path,
    dry_run: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
    only_models: list[str] | None = None,
    only_prompts: list[str] | None = None,
) -> list[dict[str, Any]]:
    _, models = load_model_config(models_path, only_models)
    prompts = load_prompt_config(prompts_path, only_prompts)
    if not models:
        raise ValueError("No enabled models found.")
    if not prompts:
        raise ValueError("No enabled prompts found.")

    all_findings: list[dict[str, Any]] = []
    parser_errors: list[str] = []
    chunk_paths = review_context.chunk_paths
    client = None if dry_run else OpenRouterClient(
        timeout_seconds=int(models[0].get("timeout_seconds", 120)),
        retries=int(models[0].get("retries", 3)),
    )

    for model in models:
        model_id = str(model["id"])
        model_temperature = temperature if temperature is not None else float(model.get("temperature", 0.1))
        for prompt in prompts:
            model_max_tokens = max_tokens if max_tokens is not None else int(prompt.get("max_tokens", model.get("max_tokens", 2500)))
            for chunk_index, chunk_path in enumerate(chunk_paths, start=1):
                prompt_id = str(prompt["id"])
                effective_prompt_id = prompt_id if len(chunk_paths) == 1 else f"{prompt_id}__chunk_{chunk_index:03d}"
                context_text = read_text(chunk_path)
                request_body = _build_request_body(
                    model_id=model_id,
                    prompt=prompt,
                    context_text=context_text,
                    source_summary=source_summary_markdown(review_context.summary),
                    page_metadata=review_context.page_metadata_text,
                    temperature=model_temperature,
                    max_tokens=model_max_tokens,
                )
                raw_path = _raw_output_path(review_context.run_dir, model_id, effective_prompt_id)
                raw_record = {
                    "run_id": review_context.run_id,
                    "model": model_id,
                    "model_label": model.get("label", ""),
                    "prompt_id": effective_prompt_id,
                    "base_prompt_id": prompt_id,
                    "chunk_path": str(chunk_path),
                    "dry_run": dry_run,
                    "created_at": utc_now_iso(),
                    "request": request_body,
                    "response": None,
                    "response_text": "",
                    "usage": {},
                    "cost": None,
                }

                if dry_run:
                    print(f"[dry-run] model={model_id} prompt={effective_prompt_id} context_chars={len(context_text)} raw={raw_path}")
                    raw_record["response"] = {"dry_run": True}
                    write_json(raw_path, raw_record)
                    continue

                assert client is not None
                response_wrapper, request_body = _send_with_structured_output_fallback(client, request_body)
                raw_record["request"] = request_body
                response = response_wrapper.get("response", {})
                response_text = extract_response_text(response)
                usage = response.get("usage", {}) if isinstance(response, dict) else {}
                raw_record.update(
                    {
                        "response": response_wrapper,
                        "response_text": response_text,
                        "usage": usage,
                        "cost": usage.get("cost") if isinstance(usage, dict) else None,
                    }
                )
                write_json(raw_path, raw_record)

                parsed, parse_error = parse_findings(response_text)
                if parse_error:
                    parser_errors.append(f"{model_id} / {effective_prompt_id}: {parse_error}")
                all_findings.extend(normalize_findings(parsed, model_id, effective_prompt_id))

    write_json(review_context.run_dir / "normalized_findings.json", all_findings)
    write_csv(review_context.run_dir / "normalized_findings.csv", all_findings, NORMALIZED_FIELDS)
    if parser_errors:
        write_text(review_context.run_dir / "parser_errors.log", "\n".join(parser_errors) + "\n")
    return all_findings


def extract_response_text(response: Any) -> str:
    if not isinstance(response, dict):
        return ""
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            return "\n".join(parts)
    text = first.get("text")
    return text if isinstance(text, str) else ""


def _send_with_structured_output_fallback(
    client: OpenRouterClient,
    request_body: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        return client.chat_completion(request_body), request_body
    except RuntimeError as exc:
        message = str(exc)
        response_format = request_body.get("response_format", {})
        is_structured_schema = isinstance(response_format, dict) and response_format.get("type") == "json_schema"
        unsupported_parameters = (
            "No endpoints found that can handle the requested parameters" in message
            or "require_parameters" in message
            or "HTTP 404" in message
        )
        if not is_structured_schema or not unsupported_parameters:
            raise

        fallback_body = dict(request_body)
        fallback_body["response_format"] = {"type": "json_object"}
        fallback_body.pop("provider", None)
        metadata = dict(fallback_body.get("metadata", {}))
        metadata["structured_output_fallback"] = "json_schema_to_json_object"
        metadata["structured_output_fallback_reason"] = message[:500]
        fallback_body["metadata"] = metadata
        wrapper = client.chat_completion(fallback_body)
        wrapper["structured_output_fallback"] = {
            "from": "json_schema",
            "to": "json_object",
            "reason": message,
        }
        return wrapper, fallback_body


def _build_request_body(
    model_id: str,
    prompt: dict[str, Any],
    context_text: str,
    source_summary: str,
    page_metadata: str,
    temperature: float,
    max_tokens: int,
) -> dict[str, Any]:
    user_prompt = str(prompt.get("user", ""))
    user_prompt = user_prompt.replace("{{review_context}}", context_text)
    user_prompt = user_prompt.replace("{{source_summary}}", source_summary)
    user_prompt = user_prompt.replace("{{page_metadata}}", page_metadata)
    if page_metadata and "{{page_metadata}}" not in str(prompt.get("user", "")):
        user_prompt = f"{page_metadata}\n\n{user_prompt}"
    system_prompt = str(prompt.get("system", "You are a QA reviewer. Return JSON only."))
    return {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": _response_format(prompt),
        "provider": {"require_parameters": True},
        "metadata": {
            "tool": "local-llm-qa-evaluator",
            "prompt_id": str(prompt.get("id", "")),
        },
    }


def _response_format(prompt: dict[str, Any]) -> dict[str, Any]:
    prompt_id = str(prompt.get("id", "qa_review"))
    finding_item_schema = {
        "type": "object",
        "properties": {
            "finding_id": {"type": "string"},
            "model": {"type": "string"},
            "prompt_id": {"type": "string"},
            "review_section": {
                "type": "string",
                "enum": [
                    "errors_required_fixes",
                    "cross_page_verification",
                    "additional_recommendation",
                    "",
                ],
            },
            "issue_type": {
                "type": "string",
                "enum": [
                    "factual",
                    "contradiction",
                    "code",
                    "terminology",
                    "typo",
                    "grammar",
                    "punctuation",
                    "capitalization",
                    "heading_mismatch",
                    "clarity",
                    "alt_text",
                    "other",
                    "",
                ],
            },
            "punctuation_importance": {
                "type": "string",
                "enum": [
                    "required_for_meaning",
                    "recommended_for_readability",
                    "optional_style",
                    "not_applicable",
                    "",
                ],
            },
            "title": {"type": "string"},
            "category": {
                "type": "string",
                "enum": [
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
                ],
            },
            "severity": {
                "type": "string",
                "enum": ["critical", "high", "medium", "low", "suggestion", "unknown"],
            },
            "location": {"type": "string"},
            "evidence_from_source": {"type": "string"},
            "model_reasoning_summary": {"type": "string"},
            "expected_behavior": {"type": "string"},
            "actual_or_suspected_behavior": {"type": "string"},
            "recommendation": {"type": "string"},
            "confidence": {
                "type": "string",
                "enum": ["high", "medium", "low", "unknown"],
            },
            "needs_manual_verification": {"type": "boolean"},
        },
        "required": [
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
        ],
        "additionalProperties": False,
    }
    section_status_schema = {
        "type": "object",
        "properties": {
            "errors_required_fixes": {"type": "string"},
            "cross_page_verification": {"type": "string"},
            "additional_recommendation": {"type": "string"},
        },
        "required": [
            "errors_required_fixes",
            "cross_page_verification",
            "additional_recommendation",
        ],
        "additionalProperties": False,
    }

    properties: dict[str, Any] = {
        "findings": {
            "type": "array",
            "items": finding_item_schema,
        }
    }
    required = ["findings"]
    if prompt_id in {"course_page_text_review", "grammar_consistency_markup_review"}:
        properties["section_status"] = section_status_schema
        required.append("section_status")
    if prompt_id == "grammar_consistency_markup_review":
        properties["annotated_text"] = {"type": "string"}
        required.append("annotated_text")

    schema = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    return {
        "type": "json_schema",
        "json_schema": {
            "name": _schema_name(prompt_id),
            "strict": True,
            "schema": schema,
        },
    }


def _raw_output_path(run_dir: Path, model_id: str, prompt_id: str) -> Path:
    return ensure_dir(run_dir / "raw" / safe_filename(model_id)) / f"{safe_filename(prompt_id)}.json"


def _schema_name(prompt_id: str) -> str:
    value = "".join(char if char.isalnum() else "_" for char in safe_filename(prompt_id))
    value = value.strip("_")
    return (value or "qa_review")[:64]
