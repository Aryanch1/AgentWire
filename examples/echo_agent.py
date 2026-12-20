"""The smallest useful agent: stream a reply and finish cleanly.

Run from the repo root: python3 examples/echo_agent.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentwire import AgentSession, encode_sse_stream, validate_stream

session = AgentSession()
session.start(agent="echo")
session.activity("work", "Preparing your reply", "running")
session.snapshot({"status": "working", "words": 0})
session.stream_message("Agents stream. Apps render. One wire carries both.")
session.patch_to({"status": "done", "words": 8})
session.activity("work", "Reply ready", "done")
session.finish()

problems = validate_stream(session.events)
assert problems == [], problems
print(encode_sse_stream(session.events), end="")
