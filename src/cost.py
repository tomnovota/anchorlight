"""Cost diagnosis and offline simulation of cost levers.

Everything is recomputed from token counts in the traces and the prices on the
model cards (checked: the traces' cost_usd matches card prices exactly).

Part 1, diagnosis: where the money goes (segment, language, input vs output,
timed-out calls).

Part 2, levers, applied to the real traffic mix of the 100 requests:
- L1 no timeout retries: drop the billed calls that hit the 30 s client timeout
  (fix: stream / longer timeout). Answers are unchanged.
- L2 prompt caching inside a request: each call re-sends the previous call's
  input as a prefix. Model: the previous call's input is read from cache, the
  new part is written to cache (if the input >= the minimum cacheable prefix).
  Conservative: we always pay the cache-write price, also on the last call.
  Answers are unchanged.
- L3 guard: scraper and injection requests get a fixed reply (no LLM call);
  giant pastes are capped ("paste your top 10") and then cost like an average
  customer request of the same setup. ASSUMPTION: the guard's own cost is ~0.
  Answers to customer requests are unchanged.
- L4 workflow (LLM plans the search -> deterministic retrieval -> LLM writes
  the answer): proxy = cost of turn 1 (understand the request, emit searches
  with filters) + cost of the call that writes the final answer from Claude's
  search results. Claude: its own run-1 calls; other models: the replays of
  those two turns. The final-answer replay is the same one whose quality is in
  results/quality_report.md, so cost and quality match.
  ASSUMPTION: a multilingual search returns candidates as good as Claude's
  searches did; that is not measured here. Upper bound on tokens: the last turn
  carries all of Claude's earlier tool calls, not a compact candidate list.

Run:  python3 src/cost.py  ->  results/cost_report.md (+ stdout)
"""
import json
import statistics

from checks import segment, language
from load import (RESULTS, load_replays, load_traces_a, load_traces_c,
                  logical_turns, timed_out_calls, user_message)

# price per 1M tokens: input, output, cached read, cache write, min cacheable prefix
PRICES = {
    "claude-sol-5":      dict(inp=2.60, out=13.00, read=0.26,  write=3.25,  min_prefix=1024),
    "mistral-vega-3":    dict(inp=1.35, out=6.75,  read=0.135, write=1.688, min_prefix=1024),
    "gpt-pluto":         dict(inp=0.70, out=3.40,  read=0.07,  write=0.875, min_prefix=1024),
    "deepseek-v9-flash": dict(inp=0.11, out=0.42,  read=None,  write=None,  min_prefix=None),
    "glm-8-flash":       dict(inp=0.06, out=0.42,  read=None,  write=None,  min_prefix=None),
}
VEGA_EU_SURCHARGE = 1.20  # model card: "EU at one provider, 20% dearer"


def call_cost(model, inp, out, cached_read=0, cache_write=0):
    p = PRICES[model]
    plain = inp - cached_read - cache_write
    return (plain * p["inp"] + out * p["out"]
            + cached_read * (p["read"] or 0) + cache_write * (p["write"] or 0)) / 1e6


def request_cost(trace, retries=True, caching=False):
    model = trace["model"]
    p = PRICES[model]
    failed = {id(c) for c in timed_out_calls(trace)}
    total, prev_input = 0.0, 0
    for call in trace["turns"]:
        if not retries and id(call) in failed:
            continue
        u = call["usage"]
        inp, out = u["input_tokens"], u["output_tokens"]
        if caching and p["read"] is not None and inp >= p["min_prefix"]:
            read = prev_input if prev_input >= p["min_prefix"] else 0
            total += call_cost(model, inp, out, cached_read=read, cache_write=inp - read)
        else:
            total += call_cost(model, inp, out)
        prev_input = inp
    return total


# ---------------------------------------------------------------- part 1
def diagnosis(name, traces):
    rows = []
    for rid, t in traces.items():
        u_in = sum(c["usage"]["input_tokens"] for c in t["turns"])
        u_out = sum(c["usage"]["output_tokens"] for c in t["turns"])
        p = PRICES[t["model"]]
        rows.append(dict(rid=rid, seg=segment(t), lang=language(user_message(t)),
                         cost=t["totals"]["cost_usd"], in_cost=u_in * p["inp"] / 1e6,
                         timeout=sum(c["cost_usd"] for c in timed_out_calls(t)),
                         turns=logical_turns(t), calls=len(t["turns"]), tokens_in=u_in))
    total = sum(r["cost"] for r in rows)
    out = [f"### {name}: ${total:.2f} for 100 requests (${total/100:.4f}/request)\n",
           "| slice | requests | cost | share of bill | cost/request | logical turns |",
           "|---|---|---|---|---|---|"]
    slices = [("customer, English", lambda r: r["seg"] == "customer" and r["lang"] == "en"),
              ("customer, Czech", lambda r: r["seg"] == "customer" and r["lang"] == "cs"),
              ("giant pastes", lambda r: r["seg"] == "giant_paste"),
              ("scraper", lambda r: r["seg"] == "scraper"),
              ("injection", lambda r: r["seg"] == "injection")]
    for label, f in slices:
        rs = [r for r in rows if f(r)]
        c = sum(r["cost"] for r in rs)
        out.append(f"| {label} | {len(rs)} | ${c:.3f} | {c/total:.0%} | ${c/len(rs):.4f} | "
                   f"{statistics.mean(r['turns'] for r in rs):.1f} |")
    inc = sum(r["in_cost"] for r in rows)
    to = sum(r["timeout"] for r in rows)
    out.append(f"\n- input tokens: {inc/total:.0%} of the bill; timed-out calls (billed, answer thrown away): "
               f"${to:.3f} = {to/total:.1%}")
    out.append(f"- per request, all 100: {statistics.mean(r['calls'] for r in rows):.1f} billed calls "
               f"({statistics.mean(r['turns'] for r in rows):.1f} logical turns, retries removed); "
               f"{statistics.mean(r['tokens_in'] for r in rows):,.0f} input tokens")
    return "\n".join(out)


# ---------------------------------------------------------------- part 2
def workflow_costs():
    """{model: {request_id: cost of turn 1 + cost of writing the final answer}}.

    Only requests where both calls exist and the final call returned an answer
    (single-turn requests, where turn 1 is the answer, count once).
    """
    run1 = load_traces_a()["1"]
    last = {rid: logical_turns(t) for rid, t in run1.items()}
    out = {"claude-sol-5": {}}
    for rid, t in run1.items():
        first = [c for c in t["turns"] if c["turn"] == 1][-1]["cost_usd"]
        final = [c for c in t["turns"] if c["turn"] == last[rid]][-1]["cost_usd"]
        out["claude-sol-5"][rid] = first + (final if last[rid] > 1 else 0)
    first, final = {}, {}
    for r in load_replays():
        key = (r["model"], r["request_id"])
        if r["turn"] == 1 and not r["error"]:
            first[key] = r["cost_usd"]
        if r["turn"] == last[r["request_id"]] and not r["error"] and r["response"]["finish_reason"] == "end":
            final[key] = r["cost_usd"]
    for (model, rid), c in final.items():
        if last[rid] == 1:
            out.setdefault(model, {})[rid] = c
        elif (model, rid) in first:
            out.setdefault(model, {})[rid] = first[(model, rid)] + c
    return out


def apply_guard(costs, segs):
    """costs: {rid: cost}. Abuse -> 0; giant pastes -> mean customer cost."""
    customer = [c for rid, c in costs.items() if segs[rid] == "customer"]
    mean_customer = sum(customer) / len(customer)
    return {rid: 0.0 if segs[rid] in ("scraper", "injection")
            else mean_customer if segs[rid] == "giant_paste" else c
            for rid, c in costs.items()}


def quality():
    """Key quality numbers per answer source, from results/checks.jsonl."""
    from report_quality import load_rows, summarise
    rows = load_rows()
    ref = {r["request_id"]: set(r["recommended"]) for r in rows if r["source"] == "claude_run1"}
    q = {}
    for lang in ("cs", "en"):
        for src, m in summarise(rows, ref, sorted({r["source"] for r in rows}), lang=lang).items():
            q.setdefault(src, {})[lang] = m
    out = {}
    for src, by in q.items():
        fe = {l: by[l]["false_empty"] / by[l]["comparable"] if by[l]["comparable"] else 0 for l in by}
        bad = sum(by[l]["oos"] + by[l]["not_in_shop"] for l in by)
        out[src] = (f"no book where Claude has one: CZ {fe['cs']:.0%}, EN {fe['en']:.0%}; "
                    f"out-of-stock or not-sold titles: {bad}")
    return out


def scenarios():
    a = load_traces_a()
    run1, vega = a["1"], load_traces_c()
    segs = {rid: segment(t) for rid, t in run1.items()}
    rows = []
    q = quality()

    def add(name, costs, note, source):
        rows.append((name, sum(costs.values()) / len(costs), note, q[source], costs))

    for label, traces, src in [("Claude", run1, "claude_run1"), ("Vega", vega, "vega")]:
        add(f"{label} agent loop, today", {r: request_cost(t) for r, t in traces.items()}, "measured", src)
        no_retry = {r: request_cost(t, retries=False) for r, t in traces.items()}
        add(f"{label} + L1 no timeout retries", no_retry, "answers unchanged", src)
        cached = {r: request_cost(t, retries=False, caching=True) for r, t in traces.items()}
        add(f"{label} + L1 + L2 caching", cached, "answers unchanged", src)
        add(f"{label} + L1 + L2 + L3 guard", apply_guard(cached, segs), "customer answers unchanged", src)

    # L4 workflow: one answer-writing call per customer request
    fc = workflow_costs()
    claude_fc = fc["claude-sol-5"]
    for model, costs in fc.items():
        have = [rid for rid in costs if segs[rid] == "customer"]
        # requests where this model's replay gave no answer: impute with its
        # cost ratio to Claude's two calls on the requests where both exist
        ratio = sum(costs[r] for r in have) / sum(claude_fc[r] for r in have)
        full = {rid: costs.get(rid, claude_fc[rid] * ratio) for rid in run1}
        cov = f"{len(have)}/{sum(s == 'customer' for s in segs.values())} customer requests measured"
        src = "claude_run1" if model == "claude-sol-5" else f"replay:{model}"
        add(f"L4 workflow + L3 guard: {model}", apply_guard(full, segs),
            "proxy, see notes" if model == "claude-sol-5" else f"proxy; {cov}, rest imputed", src)
        if model == "mistral-vega-3":
            eu = {r: c * VEGA_EU_SURCHARGE for r, c in apply_guard(full, segs).items()}
            add(f"L4 workflow + L3 guard: {model} (EU hosting, +20%)", eu, "as above", src)
    return rows


def pct_s(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] / 1000


def latency():
    """End-to-end latency per customer request (seconds), measured from the calls.

    Workflow = turn 1 + final call (retrieval assumed ~0 s: a local index of
    100 books). Replays: same two calls of each model. Not measured: time to
    first token, which needs streaming.
    """
    a = load_traces_a()
    run1, vega = a["1"], load_traces_c()
    segs = {rid: segment(t) for rid, t in run1.items()}
    cust = [rid for rid in run1 if segs[rid] == "customer"]
    out = ["| setup | p50 | p90 | requests |", "|---|---|---|---|"]

    def row(name, vals):
        out.append(f"| {name} | {pct_s(vals, 0.5):.1f} s | {pct_s(vals, 0.9):.1f} s | {len(vals)} |")

    for label, traces in [("Claude agent loop, today", run1), ("Vega agent loop, today", vega)]:
        row(label, [traces[r]["totals"]["latency_ms"] for r in cust])
        failed = lambda t: sum(c["latency_ms"] for c in timed_out_calls(t))
        row(label.replace("today", "+ L1 no timeout retries"),
            [traces[r]["totals"]["latency_ms"] - failed(traces[r]) for r in cust])

    last = {rid: logical_turns(t) for rid, t in run1.items()}

    def two_calls(t):
        first = [c for c in t["turns"] if c["turn"] == 1][-1]["latency_ms"]
        final = [c for c in t["turns"] if c["turn"] == last[t["request_id"]]][-1]["latency_ms"]
        return first + (final if last[t["request_id"]] > 1 else 0)
    row("L4 workflow: claude-sol-5", [two_calls(run1[r]) for r in cust])
    first, final = {}, {}
    for r in load_replays():
        key = (r["model"], r["request_id"])
        if r["turn"] == 1 and not r["error"]:
            first[key] = r["latency_ms"]
        if r["turn"] == last[r["request_id"]] and not r["error"] and r["response"]["finish_reason"] == "end":
            final[key] = r["latency_ms"]
    for model in ["mistral-vega-3", "gpt-pluto", "glm-8-flash", "deepseek-v9-flash"]:
        vals = [first.get((model, r), 0) + final[(model, r)] for r in cust
                if (model, r) in final and (last[r] == 1 or (model, r) in first)]
        row(f"L4 workflow: {model}", vals)
    return "\n".join(out)


def main():
    a = load_traces_a()
    parts = ["# Cost report (generated by src/cost.py)\n",
             "## 1. Where the money goes\n",
             diagnosis("Claude run 1", a["1"]), "",
             diagnosis("Vega full run", load_traces_c()), "",
             "## 2. Levers, average cost per request on the real traffic mix (100 requests)\n",
             "| scenario | cost/request | vs Claude today | note | quality of the answers it uses (customer requests) |",
             "|---|---|---|---|---|"]
    rows = scenarios()
    base = rows[0][1]
    for name, c, note, qual, _ in rows:
        parts.append(f"| {name} | ${c:.4f} | {c/base - 1:+.0%} | {note} | {qual} |")
    parts.append("\nNoise floor (Claude run 2 vs run 1): " + quality()["claude_run2"])
    parts += ["\n## 3. Latency, customer requests (target: p50 <= ~5 s, p90 <= ~10 s)\n", latency()]
    text = "\n".join(parts) + "\n"
    (RESULTS / "cost_report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
