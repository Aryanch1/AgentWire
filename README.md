# AgentWire

Typed events between any agent and any app, by Aryanmouli Cherupalli.

Agents do not answer in one block. They stream words, ask the app to run
tools, update shared state, show progress and pause for a human decision.
Every framework wires that up in its own way, so every app starts over.
AgentWire gives both sides one ordered stream of small typed events. The
agent emits events. Any app renders them. The same agent can power a web
page, a phone, a terminal or a chat window without new wiring each time.

Plain Python, standard library only. No model call and no key needed to
try the demo.

## What You Get

* Fourteen typed events covering runs, streamed messages, tool requests,
  shared state, activity, approvals and custom app events
* One envelope on every event with version, id, thread, run and sequence
* Stream validation that catches broken order and broken lifecycles
* Shared state with one snapshot, then small patch operations
* Two wire formats: JSON lines for files and server sent events for HTTP
* A client reducer that folds events into messages, tools and state
* A demo agent, a demo server with a live page, and a small command line

## Quick Start

```bash
python3 -m agentwire demo --prompt "launch a small study app"
python3 -m agentwire demo --prompt "launch a small study app" --format jsonl > run.jsonl
python3 -m agentwire validate run.jsonl
python3 -m agentwire replay run.jsonl
python3 -m agentwire serve --port 8765
```

Open the printed address, send a prompt, and watch the reply, the shared
state and the event log update as events arrive.

## Commands

| Command | Job |
| --- | --- |
| `demo` | Print one demo run as server sent events or JSON lines |
| `validate FILE` | Check a saved stream for order and lifecycle problems |
| `replay FILE` | Fold a saved stream into the view an app would render |
| `catalog` | Print every event type and its required fields as JSON |
| `serve` | Run the demo server and its live page |

## The Events

| Event | Meaning |
| --- | --- |
| `run.started` | A run begins |
| `run.finished` | A run ends, completed or paused for a human |
| `run.failed` | A run ends with an error |
| `message.started` | A streamed message opens |
| `message.delta` | One chunk of a streamed message |
| `message.finished` | A streamed message closes |
| `tool.requested` | The agent asks the app to run a tool |
| `tool.result` | The app answers a tool request |
| `state.snapshot` | The full shared state, sent once |
| `state.patch` | Small edits to the shared state |
| `activity.updated` | Progress the app can show |
| `approval.requested` | The agent pauses for a human decision |
| `approval.resolved` | A human decision arrives |
| `custom` | An app specific event with a clear name |

## How A Run Flows

The app sends one prompt. The agent opens a run, streams its reply in
chunks, asks the app to show a card through a tool request, keeps the
shared state current with patches, and pauses with an approval question.
That pause is a normal ending with outcome interrupt, so the next run can
resume from the human decision instead of starting over.

Validation is strict on purpose. Sequence numbers must climb, messages
must open before they stream, tool results must answer open requests,
and nothing may arrive after the run ends. A stream that passes can be
saved, replayed and rendered anywhere with confidence.

## Use It As A Library

```python
from agentwire import AgentSession, ClientView, encode_sse_stream, validate_stream

session = AgentSession()
session.start(agent="planner")
session.snapshot({"status": "working", "steps": []})
session.stream_message("Here is the plan, one small step at a time.")
call_id = session.request_tool("show_plan_card", {"title": "Your plan"})
session.tool_result(call_id, {"shown": True})
session.request_approval("Approve this plan?", options=["approve", "smaller"])
session.finish(outcome="interrupt")

assert validate_stream(session.events) == []
view = ClientView().apply_all(session.events)
print(view.status, view.pending_approvals)
print(encode_sse_stream(session.events))
```

## Examples

```bash
python3 examples/echo_agent.py
python3 examples/replay_client.py
```

The sample stream in the examples folder is a saved demo run. Validate
it, replay it, or feed it to your own client while you build.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Author

Built and maintained by Aryanmouli Cherupalli.
Portfolio: https://aryanmoulich.vercel.app
GitHub: https://github.com/Aryanch1

## License

MIT. Copyright (c) Aryanmouli Cherupalli.
