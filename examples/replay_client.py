"""Replay the saved sample stream the way an app would render it.

Run from the repo root: python3 examples/replay_client.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentwire import ClientView, decode_any, validate_stream

path = Path(__file__).with_name("sample_stream.jsonl")
events = decode_any(path.read_text(encoding="utf-8"))
problems = validate_stream(events)
assert problems == [], problems
view = ClientView().apply_all(events)
print(json.dumps(view.summary(), indent=2))
