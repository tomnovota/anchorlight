"""Load the raw trace files into plain Python structures.

Nothing here changes the data; it only reads `data/` and adds small helpers.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_traces_a():
    """claude-sol-5. Returns {run: {request_id: trace}} for run '1' (real traffic) and '2' (re-sent)."""
    out = {}
    for t in read_jsonl(DATA / "traces_A.jsonl"):
        out.setdefault(str(t["run"]), {})[t["request_id"]] = t
    return out


def load_traces_c():
    """mistral-vega-3 full runs. Returns {request_id: trace}."""
    return {t["request_id"]: t for t in read_jsonl(DATA / "traces_C.jsonl")}


def load_replays():
    """Single-turn replays on Claude run-1 history. Returns a list of rows."""
    return read_jsonl(DATA / "replays.jsonl")


def user_message(trace):
    """The customer's message (every request is [system, user, ...])."""
    msgs = trace["turns"][0]["request"]["messages"]
    return next(m["content"] for m in msgs if m["role"] == "user")


def all_messages(trace):
    """Full message list as seen by the model on the last turn, plus the final answer."""
    return trace["turns"][-1]["request"]["messages"]


def timed_out_calls(trace):
    """Calls that were sent again with the same turn number.

    In the traces, a call that hits the client's 30 s timeout is re-sent with an
    identical request. The first attempt is still billed and its latency counted.
    """
    t = trace["turns"]
    return [a for a, b in zip(t, t[1:]) if a["turn"] == b["turn"]]


def logical_turns(trace):
    """Number of distinct model turns (retries not counted)."""
    return len({t["turn"] for t in trace["turns"]})


def tool_results(trace):
    """Yield (tool_name, arguments, parsed_result) for every tool call in a trace."""
    msgs = all_messages(trace)
    calls = {}
    for m in msgs:
        for c in m.get("tool_calls") or []:
            calls[c["id"]] = c
    for m in msgs:
        if m["role"] == "tool":
            call = calls.get(m["tool_call_id"])
            content = m["content"]
            if isinstance(content, str):
                try:
                    content = json.loads(content)
                except json.JSONDecodeError:
                    pass
            yield call["name"], call["arguments"], content
