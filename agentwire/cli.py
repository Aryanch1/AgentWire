"""Command line: demo, validate, replay, catalog and serve."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import build_demo_events
from .client import ClientView
from .codec import decode_any, encode_jsonl, encode_sse_stream
from .events import EVENT_CATALOG, PROTOCOL_VERSION, validate_stream


def _read_events(path: str):
    return decode_any(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentwire", description="Typed events between an agent and an app.")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="print one demo run as a stream")
    demo.add_argument("--prompt", default="launch a small study app")
    demo.add_argument("--format", choices=["sse", "jsonl"], default="sse")

    validate = sub.add_parser("validate", help="check a saved stream file")
    validate.add_argument("path")

    replay = sub.add_parser("replay", help="fold a saved stream into a client view")
    replay.add_argument("path")

    sub.add_parser("catalog", help="print every event type as JSON")

    serve = sub.add_parser("serve", help="run the demo server")
    serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)

    if args.command == "demo":
        events = build_demo_events(args.prompt)
        sys.stdout.write(encode_sse_stream(events) if args.format == "sse" else encode_jsonl(events))
        return 0
    if args.command == "catalog":
        print(json.dumps({"version": PROTOCOL_VERSION, "events": EVENT_CATALOG}, indent=2))
        return 0
    if args.command == "serve":
        from .server import serve as run_server

        run_server(args.port)
        return 0
    try:
        events = _read_events(args.path)
    except (OSError, ValueError) as error:
        print(f"could not read stream: {error}", file=sys.stderr)
        return 1
    problems = validate_stream(events)
    if args.command == "validate":
        if problems:
            for problem in problems:
                print(problem)
            return 1
        print(f"ok: {len(events)} events, stream is valid")
        return 0
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    print(json.dumps(ClientView().apply_all(events).summary(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
