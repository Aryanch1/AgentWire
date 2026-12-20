"""A small deterministic demo agent. No model call, no key, same output."""

from __future__ import annotations

from typing import Any

from .session import AgentSession


def plan_steps(prompt: str) -> list[str]:
    topic = prompt.strip().rstrip(".") or "your idea"
    return [
        f"Name the goal behind {topic} in one clear sentence",
        "List the smallest version that proves the idea works",
        "Build that version and show it to one real person",
        "Write down what they said and pick the next step",
    ]


def build_demo_events(
    prompt: str = "launch a small study app",
    thread_id: str | None = None,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """One full run: activity, shared state, a streamed reply, a tool the
    app renders, and a pause where a human decides what happens next."""
    session = AgentSession(thread_id=thread_id, run_id=run_id)
    steps = plan_steps(prompt)
    session.start(agent="planner")
    session.activity("thinking", "Reading your request", "running")
    session.snapshot({"prompt": prompt, "status": "working", "steps": []})
    session.stream_message(
        f"Here is a clear plan for {prompt.strip() or 'your idea'}. "
        "Four small steps, each one easy to check before you move on."
    )
    session.patch_to({"prompt": prompt, "status": "working", "steps": steps})
    call_id = session.request_tool(
        "show_plan_card",
        {"title": "Your plan", "items": steps},
    )
    session.tool_result(call_id, {"shown": True})
    session.activity("thinking", "Plan ready", "done")
    session.patch_to({"prompt": prompt, "status": "waiting", "steps": steps})
    session.request_approval(
        "Approve this plan, or ask for a smaller first step?",
        options=["approve", "smaller"],
    )
    session.finish(outcome="interrupt")
    return session.events
