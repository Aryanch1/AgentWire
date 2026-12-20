"""Wire formats: JSON lines for files and logs, server sent events for HTTP."""

from __future__ import annotations

import json
from typing import Any, Iterable


def encode_jsonl(events: Iterable[dict[str, Any]]) -> str:
    return "".join(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n" for event in events)


def decode_jsonl(text: str) -> list[dict[str, Any]]:
    events = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"line {number} is not valid JSON: {error.msg}") from None
    return events


def encode_sse(event: dict[str, Any]) -> str:
    """One server sent event block. The id line carries the sequence number."""
    data = json.dumps(event, ensure_ascii=False, sort_keys=True)
    return f"id: {event.get('seq', 0)}\nevent: {event.get('type', 'message')}\ndata: {data}\n\n"


def encode_sse_stream(events: Iterable[dict[str, Any]]) -> str:
    return "".join(encode_sse(event) for event in events)


def decode_sse(text: str) -> list[dict[str, Any]]:
    """Read server sent event blocks back into events.

    Comment lines that start with a colon are heartbeats and are skipped.
    A block with several data lines joins them with newlines, as the
    format requires.
    """
    events: list[dict[str, Any]] = []
    data_lines: list[str] = []

    def flush() -> None:
        if not data_lines:
            return
        raw = "\n".join(data_lines)
        try:
            events.append(json.loads(raw))
        except json.JSONDecodeError as error:
            raise ValueError(f"event block is not valid JSON: {error.msg}") from None
        data_lines.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        if line == "":
            flush()
        elif line.startswith(":"):
            continue
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip(" "))
        # id and event lines are routing hints. The JSON payload is the truth.
    flush()
    return events


def decode_any(text: str) -> list[dict[str, Any]]:
    """Decode either format, chosen by looking at the first real line."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("data:", "event:", "id:", ":")):
            return decode_sse(text)
        return decode_jsonl(text)
    return []
