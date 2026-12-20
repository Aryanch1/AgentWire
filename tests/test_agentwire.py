import copy
import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentwire import (
    EVENT_CATALOG,
    AgentSession,
    ClientView,
    apply_patch,
    build_demo_events,
    decode_any,
    decode_jsonl,
    decode_sse,
    diff_state,
    encode_jsonl,
    encode_sse_stream,
    make_event,
    validate_event,
    validate_stream,
)
from agentwire.cli import main as cli_main
from agentwire.server import Handler


def small_stream():
    session = AgentSession(thread_id="t1", run_id="r1")
    session.start(agent="tester")
    session.stream_message("Hello brave new app")
    session.finish()
    return session.events


class EventTests(unittest.TestCase):
    def test_catalog_covers_every_family(self):
        for name in ("run.started", "message.delta", "tool.requested", "state.patch", "approval.requested"):
            self.assertIn(name, EVENT_CATALOG)

    def test_make_event_envelope(self):
        event = make_event("custom", "t", "r", 0, {"name": "ping"}, event_id="e1", timestamp=1.5)
        self.assertEqual(event["version"], "1.0")
        self.assertEqual(validate_event(event), [])

    def test_unknown_type_rejected(self):
        with self.assertRaises(ValueError):
            make_event("nope", "t", "r", 0)

    def test_missing_payload_field_reported(self):
        event = make_event("message.delta", "t", "r", 0, {"message_id": "m"})
        self.assertTrue(any("text" in problem for problem in validate_event(event)))

    def test_bad_role_and_outcome_reported(self):
        role = make_event("message.started", "t", "r", 0, {"message_id": "m", "role": "narrator"})
        outcome = make_event("run.finished", "t", "r", 1, {"outcome": "maybe"})
        self.assertTrue(validate_event(role))
        self.assertTrue(validate_event(outcome))

    def test_small_stream_is_valid(self):
        self.assertEqual(validate_stream(small_stream()), [])

    def test_stream_must_open_with_run_started(self):
        events = small_stream()[1:]
        self.assertTrue(any("run.started" in problem for problem in validate_stream(events)))

    def test_seq_must_increase(self):
        events = copy.deepcopy(small_stream())
        events[2]["seq"] = events[1]["seq"]
        self.assertTrue(any("seq" in problem for problem in validate_stream(events)))

    def test_delta_without_open_message_reported(self):
        session = AgentSession(thread_id="t", run_id="r")
        session.start()
        session.message_delta("ghost", "boo")
        session.finish()
        self.assertTrue(any("not open" in problem for problem in validate_stream(session.events)))

    def test_tool_result_without_request_reported(self):
        session = AgentSession(thread_id="t", run_id="r")
        session.start()
        session.tool_result("ghost", {})
        session.finish()
        self.assertTrue(any("tool result" in problem for problem in validate_stream(session.events)))

    def test_event_after_terminal_reported(self):
        events = small_stream()
        late = make_event("custom", "t1", "r1", 99, {"name": "late"})
        self.assertTrue(any("after the run ended" in problem for problem in validate_stream(events + [late])))

    def test_unfinished_stream_reported(self):
        self.assertTrue(any("never ended" in problem for problem in validate_stream(small_stream()[:-1])))

    def test_emit_after_finish_raises(self):
        session = AgentSession()
        session.start()
        session.finish()
        with self.assertRaises(RuntimeError):
            session.custom("late")


class CodecTests(unittest.TestCase):
    def test_jsonl_round_trip(self):
        events = build_demo_events("test the wire")
        self.assertEqual(decode_jsonl(encode_jsonl(events)), events)

    def test_sse_round_trip(self):
        events = build_demo_events("test the wire")
        self.assertEqual(decode_sse(encode_sse_stream(events)), events)

    def test_sse_heartbeat_lines_are_skipped(self):
        events = small_stream()
        text = ": heartbeat\n\n" + encode_sse_stream(events)
        self.assertEqual(decode_sse(text), events)

    def test_decode_any_picks_the_format(self):
        events = small_stream()
        self.assertEqual(decode_any(encode_jsonl(events)), events)
        self.assertEqual(decode_any(encode_sse_stream(events)), events)
        self.assertEqual(decode_any(""), [])

    def test_bad_jsonl_names_the_line(self):
        with self.assertRaisesRegex(ValueError, "line 2"):
            decode_jsonl('{"ok": true}\nnot json\n')


class StateTests(unittest.TestCase):
    def test_apply_patch_add_replace_remove(self):
        state = {"plan": {"steps": ["a", "b"]}, "status": "working"}
        result = apply_patch(state, [
            {"op": "replace", "path": "/status", "value": "done"},
            {"op": "add", "path": "/plan/steps/-", "value": "c"},
            {"op": "remove", "path": "/plan/steps/0"},
        ])
        self.assertEqual(result, {"plan": {"steps": ["b", "c"]}, "status": "done"})
        self.assertEqual(state["status"], "working")

    def test_patch_escaped_keys(self):
        result = apply_patch({"a/b": 1, "c~d": 2}, [
            {"op": "replace", "path": "/a~1b", "value": 3},
            {"op": "replace", "path": "/c~0d", "value": 4},
        ])
        self.assertEqual(result, {"a/b": 3, "c~d": 4})

    def test_patch_errors_are_clear(self):
        with self.assertRaises(ValueError):
            apply_patch({}, [{"op": "remove", "path": "/missing"}])
        with self.assertRaises(ValueError):
            apply_patch({"items": []}, [{"op": "replace", "path": "/items/3", "value": 1}])

    def test_diff_then_apply_reaches_the_target(self):
        old = {"status": "working", "steps": ["a"], "extra": True}
        new = {"status": "done", "steps": ["a", "b"], "owner": "aryan"}
        self.assertEqual(apply_patch(old, diff_state(old, new)), new)

    def test_diff_of_equal_state_is_empty(self):
        self.assertEqual(diff_state({"a": [1, 2]}, {"a": [1, 2]}), [])


class ClientAndDemoTests(unittest.TestCase):
    def test_demo_stream_is_valid_and_interrupts_for_approval(self):
        events = build_demo_events("learn guitar")
        self.assertEqual(validate_stream(events), [])
        view = ClientView().apply_all(events)
        self.assertEqual(view.status, "interrupted")
        self.assertEqual(len(view.pending_approvals), 1)
        self.assertEqual(len(view.state["steps"]), 4)
        self.assertIn("learn guitar", view.transcript()[0]["text"])

    def test_client_assembles_streamed_message(self):
        view = ClientView().apply_all(small_stream())
        self.assertEqual(view.transcript(), [{"role": "agent", "text": "Hello brave new app", "complete": True}])
        self.assertEqual(view.status, "completed")

    def test_client_tracks_tools_and_approvals(self):
        session = AgentSession(thread_id="t", run_id="r")
        session.start(agent="helper")
        call_id = session.request_tool("show_card", {"title": "Hi"})
        session.tool_result(call_id, {"shown": True})
        approval_id = session.request_approval("Ship it?", options=["yes", "no"])
        session.resolve_approval(approval_id, "yes")
        session.finish()
        view = ClientView().apply_all(session.events)
        self.assertTrue(view.tools[call_id]["answered"])
        self.assertEqual(view.pending_approvals, [])

    def test_patch_to_sends_only_changes(self):
        session = AgentSession(thread_id="t", run_id="r")
        session.start()
        session.snapshot({"status": "working", "count": 1})
        ops = session.patch_to({"status": "done", "count": 1})
        session.finish()
        self.assertEqual(ops, [{"op": "replace", "path": "/status", "value": "done"}])
        self.assertEqual(ClientView().apply_all(session.events).state["status"], "done")

    def test_sample_stream_file_is_valid(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "sample_stream.jsonl"
        events = decode_any(path.read_text(encoding="utf-8"))
        self.assertEqual(validate_stream(events), [])


class CliAndServerTests(unittest.TestCase):
    def test_cli_demo_and_catalog(self):
        self.assertEqual(cli_main(["demo", "--prompt", "ship it", "--format", "jsonl"]), 0)
        self.assertEqual(cli_main(["catalog"]), 0)

    def test_cli_validate_and_replay_sample(self):
        path = str(Path(__file__).resolve().parents[1] / "examples" / "sample_stream.jsonl")
        self.assertEqual(cli_main(["validate", path]), 0)
        self.assertEqual(cli_main(["replay", path]), 0)
        self.assertEqual(cli_main(["validate", path + ".missing"]), 1)

    def test_server_health_page_and_stream(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/health", timeout=5) as response:
                self.assertTrue(json.loads(response.read())["ok"])
            with urllib.request.urlopen(base + "/", timeout=5) as response:
                self.assertIn("AgentWire demo", response.read().decode("utf-8"))
            request = urllib.request.Request(
                base + "/run",
                data=json.dumps({"prompt": "plan a picnic"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                events = decode_sse(response.read().decode("utf-8"))
            self.assertEqual(validate_stream(events), [])
            self.assertEqual(ClientView().apply_all(events).status, "interrupted")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
