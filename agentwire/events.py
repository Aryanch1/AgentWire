"""Typed events for AgentWire.

An agent and an app exchange one ordered stream of small typed events.
Every event carries the same envelope so any client can route, log and
replay a run without knowing which framework produced it.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

PROTOCOL_VERSION = "1.0"

# Event type -> payload fields that must be present.
EVENT_CATALOG: dict[str, dict[str, Any]] = {
    "run.started": {"required": [], "about": "A run begins."},
    "run.finished": {"required": ["outcome"], "about": "A run ends, either completed or paused for a human."},
    "run.failed": {"required": ["error"], "about": "A run ends with an error."},
    "message.started": {"required": ["message_id", "role"], "about": "A streamed message opens."},
    "message.delta": {"required": ["message_id", "text"], "about": "One chunk of a streamed message."},
    "message.finished": {"required": ["message_id"], "about": "A streamed message closes."},
    "tool.requested": {"required": ["call_id", "name", "arguments"], "about": "The agent asks the app to run a tool."},
    "tool.result": {"required": ["call_id", "result"], "about": "The app answers a tool request."},
    "state.snapshot": {"required": ["state"], "about": "The full shared state, sent once."},
    "state.patch": {"required": ["ops"], "about": "Small edits to the shared state."},
    "activity.updated": {"required": ["activity_id", "label", "status"], "about": "Progress the app can show."},
    "approval.requested": {"required": ["approval_id", "question"], "about": "The agent pauses for a human decision."},
    "approval.resolved": {"required": ["approval_id", "decision"], "about": "A human decision arrives."},
    "custom": {"required": ["name"], "about": "An app specific event with a clear name."},
}

TERMINAL_TYPES = {"run.finished", "run.failed"}
ROLES = {"user", "agent", "system", "tool"}
OUTCOMES = {"completed", "interrupt"}
ACTIVITY_STATUSES = {"running", "done", "failed"}


def make_event(
    event_type: str,
    thread_id: str,
    run_id: str,
    seq: int,
    payload: dict[str, Any] | None = None,
    event_id: str | None = None,
    timestamp: float | None = None,
) -> dict[str, Any]:
    """Build one enveloped event. Raises ValueError on an unknown type."""
    if event_type not in EVENT_CATALOG:
        raise ValueError(f"unknown event type: {event_type}")
    return {
        "version": PROTOCOL_VERSION,
        "id": event_id or uuid.uuid4().hex,
        "type": event_type,
        "thread_id": thread_id,
        "run_id": run_id,
        "seq": seq,
        "timestamp": time.time() if timestamp is None else timestamp,
        "payload": dict(payload or {}),
    }


def validate_event(event: Any) -> list[str]:
    """Return a list of problems with one event. Empty means valid."""
    problems: list[str] = []
    if not isinstance(event, dict):
        return ["event is not an object"]
    for field in ("version", "id", "type", "thread_id", "run_id", "seq", "timestamp", "payload"):
        if field not in event:
            problems.append(f"missing envelope field: {field}")
    if problems:
        return problems
    if event["version"] != PROTOCOL_VERSION:
        problems.append(f"unsupported version: {event['version']!r}")
    event_type = event["type"]
    if event_type not in EVENT_CATALOG:
        problems.append(f"unknown event type: {event_type!r}")
        return problems
    if not isinstance(event["seq"], int) or isinstance(event["seq"], bool) or event["seq"] < 0:
        problems.append("seq must be a non negative integer")
    if not isinstance(event["payload"], dict):
        problems.append("payload must be an object")
        return problems
    payload = event["payload"]
    for field in EVENT_CATALOG[event_type]["required"]:
        if field not in payload:
            problems.append(f"{event_type} payload is missing: {field}")
    if event_type == "message.started" and payload.get("role") not in ROLES:
        problems.append(f"message role must be one of {sorted(ROLES)}")
    if event_type == "run.finished" and payload.get("outcome") not in OUTCOMES:
        problems.append(f"run outcome must be one of {sorted(OUTCOMES)}")
    if event_type == "activity.updated" and payload.get("status") not in ACTIVITY_STATUSES:
        problems.append(f"activity status must be one of {sorted(ACTIVITY_STATUSES)}")
    if event_type == "state.patch":
        ops = payload.get("ops")
        if not isinstance(ops, list):
            problems.append("state.patch ops must be a list")
        else:
            for index, op in enumerate(ops):
                if not isinstance(op, dict) or op.get("op") not in {"add", "replace", "remove"}:
                    problems.append(f"state.patch op {index} needs op add, replace or remove")
                elif not isinstance(op.get("path"), str):
                    problems.append(f"state.patch op {index} needs a string path")
                elif op["op"] in {"add", "replace"} and "value" not in op:
                    problems.append(f"state.patch op {index} needs a value")
    if event_type == "tool.requested" and not isinstance(payload.get("arguments"), dict):
        problems.append("tool.requested arguments must be an object")
    return problems


def validate_stream(events: list[dict[str, Any]]) -> list[str]:
    """Check one whole run: envelope, order and lifecycle rules."""
    problems: list[str] = []
    if not events:
        return ["stream is empty"]
    for index, event in enumerate(events):
        for problem in validate_event(event):
            problems.append(f"event {index}: {problem}")
    if problems:
        return problems

    thread_id = events[0]["thread_id"]
    run_id = events[0]["run_id"]
    last_seq = -1
    started = False
    terminal_seen = False
    open_messages: set[str] = set()
    seen_messages: set[str] = set()
    open_tools: set[str] = set()
    seen_tools: set[str] = set()
    pending_approvals: set[str] = set()
    seen_approvals: set[str] = set()

    for index, event in enumerate(events):
        event_type = event["type"]
        payload = event["payload"]
        where = f"event {index} ({event_type})"
        if event["thread_id"] != thread_id or event["run_id"] != run_id:
            problems.append(f"{where}: thread or run changed mid stream")
        if event["seq"] <= last_seq:
            problems.append(f"{where}: seq must strictly increase")
        last_seq = event["seq"]
        if terminal_seen:
            problems.append(f"{where}: event arrived after the run ended")
            continue
        if index == 0 and event_type != "run.started":
            problems.append(f"{where}: a stream must open with run.started")
        if event_type == "run.started":
            if started:
                problems.append(f"{where}: run.started appeared twice")
            started = True
        elif event_type in TERMINAL_TYPES:
            if open_messages:
                problems.append(f"{where}: run ended with open messages {sorted(open_messages)}")
            terminal_seen = True
        elif event_type == "message.started":
            message_id = payload["message_id"]
            if message_id in seen_messages:
                problems.append(f"{where}: message id reused: {message_id}")
            seen_messages.add(message_id)
            open_messages.add(message_id)
        elif event_type in {"message.delta", "message.finished"}:
            message_id = payload["message_id"]
            if message_id not in open_messages:
                problems.append(f"{where}: message is not open: {message_id}")
            if event_type == "message.finished":
                open_messages.discard(message_id)
        elif event_type == "tool.requested":
            call_id = payload["call_id"]
            if call_id in seen_tools:
                problems.append(f"{where}: tool call id reused: {call_id}")
            seen_tools.add(call_id)
            open_tools.add(call_id)
        elif event_type == "tool.result":
            call_id = payload["call_id"]
            if call_id not in open_tools:
                problems.append(f"{where}: tool result without an open request: {call_id}")
            open_tools.discard(call_id)
        elif event_type == "approval.requested":
            approval_id = payload["approval_id"]
            if approval_id in seen_approvals:
                problems.append(f"{where}: approval id reused: {approval_id}")
            seen_approvals.add(approval_id)
            pending_approvals.add(approval_id)
        elif event_type == "approval.resolved":
            approval_id = payload["approval_id"]
            if approval_id not in pending_approvals:
                problems.append(f"{where}: approval resolved without a request: {approval_id}")
            pending_approvals.discard(approval_id)
    if not started:
        problems.append("stream never started the run")
    if not terminal_seen:
        problems.append("stream never ended the run")
    return problems
