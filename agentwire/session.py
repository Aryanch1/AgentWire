"""The agent side: build one run as an ordered list of events."""

from __future__ import annotations

import uuid
from typing import Any

from .events import make_event
from .state import diff_state


def _short_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class AgentSession:
    """Collect events for one run.

    >>> session = AgentSession(thread_id="t1", run_id="r1")
    >>> session.start(agent="planner")
    >>> session.stream_message("Hello there friend")
    >>> session.finish()
    >>> [event["type"] for event in session.events][:2]
    ['run.started', 'message.started']
    """

    def __init__(self, thread_id: str | None = None, run_id: str | None = None) -> None:
        self.thread_id = thread_id or _short_id("thread")
        self.run_id = run_id or _short_id("run")
        self.events: list[dict[str, Any]] = []
        self.state: Any = None
        self._seq = 0
        self._ended = False

    def emit(self, event_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._ended:
            raise RuntimeError("this run has already ended")
        event = make_event(event_type, self.thread_id, self.run_id, self._seq, payload)
        self._seq += 1
        self.events.append(event)
        if event_type in {"run.finished", "run.failed"}:
            self._ended = True
        return event

    def start(self, agent: str = "agent", **extra: Any) -> dict[str, Any]:
        return self.emit("run.started", {"agent": agent, **extra})

    def finish(self, outcome: str = "completed") -> dict[str, Any]:
        return self.emit("run.finished", {"outcome": outcome})

    def fail(self, error: str) -> dict[str, Any]:
        return self.emit("run.failed", {"error": error})

    def open_message(self, role: str = "agent", message_id: str | None = None) -> str:
        message_id = message_id or _short_id("msg")
        self.emit("message.started", {"message_id": message_id, "role": role})
        return message_id

    def message_delta(self, message_id: str, text: str) -> None:
        self.emit("message.delta", {"message_id": message_id, "text": text})

    def close_message(self, message_id: str) -> None:
        self.emit("message.finished", {"message_id": message_id})

    def stream_message(self, text: str, role: str = "agent", words_per_chunk: int = 3) -> str:
        """Send a whole message in small word chunks, like a model would."""
        if words_per_chunk < 1:
            raise ValueError("words_per_chunk must be at least 1")
        message_id = self.open_message(role=role)
        words = text.split(" ")
        chunks = [" ".join(words[i : i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)]
        for index, chunk in enumerate(chunks):
            suffix = " " if index < len(chunks) - 1 else ""
            self.message_delta(message_id, chunk + suffix)
        self.close_message(message_id)
        return message_id

    def request_tool(self, name: str, arguments: dict[str, Any], call_id: str | None = None) -> str:
        call_id = call_id or _short_id("call")
        self.emit("tool.requested", {"call_id": call_id, "name": name, "arguments": arguments})
        return call_id

    def tool_result(self, call_id: str, result: Any) -> None:
        self.emit("tool.result", {"call_id": call_id, "result": result})

    def snapshot(self, state: Any) -> None:
        self.state = state
        self.emit("state.snapshot", {"state": state})

    def patch(self, ops: list[dict[str, Any]]) -> None:
        self.emit("state.patch", {"ops": ops})

    def patch_to(self, new_state: Any) -> list[dict[str, Any]]:
        """Diff the current shared state against a new one and send the ops."""
        ops = diff_state(self.state, new_state)
        if ops:
            self.patch(ops)
        self.state = new_state
        return ops

    def activity(self, activity_id: str, label: str, status: str = "running") -> None:
        self.emit("activity.updated", {"activity_id": activity_id, "label": label, "status": status})

    def request_approval(self, question: str, options: list[str] | None = None, approval_id: str | None = None) -> str:
        approval_id = approval_id or _short_id("approval")
        payload: dict[str, Any] = {"approval_id": approval_id, "question": question}
        if options is not None:
            payload["options"] = options
        self.emit("approval.requested", payload)
        return approval_id

    def resolve_approval(self, approval_id: str, decision: str) -> None:
        self.emit("approval.resolved", {"approval_id": approval_id, "decision": decision})

    def custom(self, name: str, data: Any = None) -> None:
        self.emit("custom", {"name": name, "data": data})
