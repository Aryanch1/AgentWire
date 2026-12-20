"""The app side: fold an event stream into something a screen can render."""

from __future__ import annotations

import copy
from typing import Any, Iterable

from .state import apply_patch


class ClientView:
    """A small reducer. Feed it events in order, render from its fields."""

    def __init__(self) -> None:
        self.status = "idle"
        self.agent: str | None = None
        self.error: str | None = None
        self.messages: list[dict[str, Any]] = []
        self._messages_by_id: dict[str, dict[str, Any]] = {}
        self.tools: dict[str, dict[str, Any]] = {}
        self.state: Any = None
        self.activities: dict[str, dict[str, Any]] = {}
        self.approvals: dict[str, dict[str, Any]] = {}
        self.custom_events: list[dict[str, Any]] = []
        self.event_count = 0

    def apply(self, event: dict[str, Any]) -> None:
        event_type = event["type"]
        payload = event["payload"]
        self.event_count += 1
        if event_type == "run.started":
            self.status = "running"
            self.agent = payload.get("agent")
        elif event_type == "run.finished":
            self.status = "interrupted" if payload.get("outcome") == "interrupt" else "completed"
        elif event_type == "run.failed":
            self.status = "failed"
            self.error = payload.get("error")
        elif event_type == "message.started":
            message = {"message_id": payload["message_id"], "role": payload["role"], "text": "", "complete": False}
            self.messages.append(message)
            self._messages_by_id[payload["message_id"]] = message
        elif event_type == "message.delta":
            message = self._messages_by_id.get(payload["message_id"])
            if message is not None:
                message["text"] += payload.get("text", "")
        elif event_type == "message.finished":
            message = self._messages_by_id.get(payload["message_id"])
            if message is not None:
                message["complete"] = True
        elif event_type == "tool.requested":
            self.tools[payload["call_id"]] = {
                "name": payload["name"],
                "arguments": copy.deepcopy(payload.get("arguments", {})),
                "result": None,
                "answered": False,
            }
        elif event_type == "tool.result":
            tool = self.tools.setdefault(payload["call_id"], {"name": None, "arguments": {}})
            tool["result"] = copy.deepcopy(payload.get("result"))
            tool["answered"] = True
        elif event_type == "state.snapshot":
            self.state = copy.deepcopy(payload.get("state"))
        elif event_type == "state.patch":
            self.state = apply_patch(self.state, payload.get("ops", []))
        elif event_type == "activity.updated":
            self.activities[payload["activity_id"]] = {"label": payload["label"], "status": payload["status"]}
        elif event_type == "approval.requested":
            self.approvals[payload["approval_id"]] = {
                "question": payload["question"],
                "options": payload.get("options", []),
                "decision": None,
            }
        elif event_type == "approval.resolved":
            approval = self.approvals.setdefault(payload["approval_id"], {"question": None, "options": []})
            approval["decision"] = payload.get("decision")
        elif event_type == "custom":
            self.custom_events.append({"name": payload.get("name"), "data": copy.deepcopy(payload.get("data"))})

    def apply_all(self, events: Iterable[dict[str, Any]]) -> "ClientView":
        for event in events:
            self.apply(event)
        return self

    @property
    def pending_approvals(self) -> list[dict[str, Any]]:
        return [
            {"approval_id": approval_id, **approval}
            for approval_id, approval in self.approvals.items()
            if approval.get("decision") is None
        ]

    def transcript(self) -> list[dict[str, Any]]:
        return [
            {"role": message["role"], "text": message["text"], "complete": message["complete"]}
            for message in self.messages
        ]

    def summary(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "agent": self.agent,
            "error": self.error,
            "events": self.event_count,
            "transcript": self.transcript(),
            "tools": self.tools,
            "state": self.state,
            "activities": self.activities,
            "pending_approvals": self.pending_approvals,
            "custom_events": self.custom_events,
        }
