from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    import yaml
except ImportError:  # pragma: no cover - covered by runtime error path
    yaml = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def make_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def write_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8")


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_yaml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if yaml is None:
        return _load_simple_yaml(text)
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def _load_simple_yaml(text: str) -> dict[str, Any]:
    """Small fallback parser for this project's config files.

    It supports mappings, lists of mappings, scalar values, booleans, numbers,
    comments, and literal block scalars. It is intentionally not a full YAML
    implementation.
    """
    lines = text.splitlines()
    data, index = _parse_mapping(lines, 0, 0)
    _ = index
    return data


def _parse_mapping(lines: list[str], index: int, indent: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while index < len(lines):
        raw = lines[index]
        if not raw.strip() or raw.lstrip().startswith("#"):
            index += 1
            continue
        current_indent = _indent(raw)
        if current_indent < indent:
            break
        if current_indent > indent:
            break
        stripped = raw[current_indent:]
        if stripped.startswith("- "):
            break
        if ":" not in stripped:
            index += 1
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = _strip_inline_comment(value.strip())
        if value == "|":
            block, index = _parse_block(lines, index + 1, current_indent)
            result[key] = block
            continue
        if value == "":
            next_index = _next_content_index(lines, index + 1)
            if next_index < len(lines) and _indent(lines[next_index]) >= indent + 2 and lines[next_index].lstrip().startswith("- "):
                result[key], index = _parse_sequence(lines, index + 1, indent + 2)
            else:
                result[key], index = _parse_mapping(lines, index + 1, indent + 2)
            continue
        result[key] = _parse_scalar(value)
        index += 1
    return result, index


def _parse_sequence(lines: list[str], index: int, indent: int) -> tuple[list[Any], int]:
    result: list[Any] = []
    while index < len(lines):
        raw = lines[index]
        if not raw.strip() or raw.lstrip().startswith("#"):
            index += 1
            continue
        current_indent = _indent(raw)
        if current_indent < indent:
            break
        stripped = raw[current_indent:]
        if current_indent != indent or not stripped.startswith("- "):
            break
        rest = stripped[2:].strip()
        item: Any
        if not rest:
            item = {}
        elif ":" in rest:
            key, value = rest.split(":", 1)
            value = _strip_inline_comment(value.strip())
            if value == "|":
                block, index = _parse_block(lines, index + 1, current_indent)
                item = {key.strip(): block}
                extra, index = _parse_mapping(lines, index, indent + 2)
                item.update(extra)
                result.append(item)
                continue
            item = {key.strip(): _parse_scalar(value)}
        else:
            item = _parse_scalar(rest)
        index += 1
        if isinstance(item, dict):
            extra, index = _parse_mapping(lines, index, indent + 2)
            item.update(extra)
        result.append(item)
    return result, index


def _parse_block(lines: list[str], index: int, key_indent: int) -> tuple[str, int]:
    block_lines: list[str] = []
    strip_indent = key_indent + 2
    while index < len(lines):
        raw = lines[index]
        if not raw.strip():
            block_lines.append("")
            index += 1
            continue
        current_indent = _indent(raw)
        if current_indent <= key_indent:
            break
        block_lines.append(raw[strip_indent:] if len(raw) >= strip_indent else raw.lstrip())
        index += 1
    return "\n".join(block_lines).rstrip() + "\n", index


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if value.lower() in {"null", "none"}:
        return None
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def _strip_inline_comment(value: str) -> str:
    if " #" not in value:
        return value
    return value.split(" #", 1)[0].rstrip()


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _next_content_index(lines: list[str], index: int) -> int:
    while index < len(lines) and (not lines[index].strip() or lines[index].lstrip().startswith("#")):
        index += 1
    return index


def safe_filename(value: str) -> str:
    value = value.strip().replace("\\", "_").replace("/", "_")
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value)
    return value.strip("._") or "unknown"


def rel_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def load_env_file(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "\n...[truncated]"


def md_escape_table(value: Any) -> str:
    text = clean_display_text(str(value if value is not None else ""))
    return text.replace("\n", "<br>").replace("|", "\\|")


def clean_display_text(value: Any) -> str:
    text = str(value if value is not None else "")
    repaired = _repair_cp1252_mojibake(text)
    if _mojibake_score(repaired) < _mojibake_score(text):
        text = repaired
    for bad, good in _mojibake_replacements().items():
        text = text.replace(bad, good)
    return text


def _repair_cp1252_mojibake(text: str) -> str:
    try:
        return _encode_mojibake_text(text).decode("utf-8")
    except UnicodeError:
        return text


def _mojibake_score(text: str) -> int:
    return sum(text.count(marker) for marker in ("Ã", "Â", "â", "\u20ac", "\u009d", "\u009c"))


def _mojibake_replacements() -> dict[str, str]:
    def bad(hex_value: str) -> str:
        return "".join(_decode_mojibake_byte(byte) for byte in bytes.fromhex(hex_value))

    def good(hex_value: str) -> str:
        return bytes.fromhex(hex_value).decode("utf-8")

    return {
        bad("e2809c"): good("e2809c"),
        bad("e2809d"): good("e2809d"),
        bad("e28098"): good("e28098"),
        bad("e28099"): good("e28099"),
        bad("e28093"): good("e28093"),
        bad("e28094"): good("e28094"),
        bad("e280a6"): good("e280a6"),
        bad("e28692"): good("e28692"),
        bad("c2b0"): good("c2b0"),
        bad("c3a9"): good("c3a9"),
    }


def _encode_mojibake_text(text: str) -> bytes:
    chunks = []
    for char in text:
        codepoint = ord(char)
        if 0x80 <= codepoint <= 0x9F:
            chunks.append(bytes([codepoint]))
        else:
            chunks.append(char.encode("cp1252"))
    return b"".join(chunks)


def _decode_mojibake_byte(value: int) -> str:
    try:
        return bytes([value]).decode("cp1252")
    except UnicodeDecodeError:
        return chr(value)
