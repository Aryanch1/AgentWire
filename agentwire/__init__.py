"""AgentWire by Aryanmouli Cherupalli.

One ordered stream of typed events between any agent and any app:
streamed messages, tool requests the app runs, shared state, activity
and human approvals.
"""

from .agent import build_demo_events, plan_steps
from .client import ClientView
from .codec import decode_any, decode_jsonl, decode_sse, encode_jsonl, encode_sse, encode_sse_stream
from .events import EVENT_CATALOG, PROTOCOL_VERSION, make_event, validate_event, validate_stream
from .session import AgentSession
from .state import apply_patch, diff_state

__all__ = [
    "AgentSession",
    "ClientView",
    "EVENT_CATALOG",
    "PROTOCOL_VERSION",
    "apply_patch",
    "build_demo_events",
    "decode_any",
    "decode_jsonl",
    "decode_sse",
    "diff_state",
    "encode_jsonl",
    "encode_sse",
    "encode_sse_stream",
    "make_event",
    "plan_steps",
    "validate_event",
    "validate_stream",
]

__version__ = "1.0.0"
