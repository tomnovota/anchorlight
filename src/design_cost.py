"""Cost and latency model of the proposed design: directions A (lean), B (balanced,
recommended) and C (premium). See design.md.

This is a calculator, not a measurement of the new design (no model can be
called). Four kinds of inputs, kept apart:

- MEASURED from data/: tokens per candidate book, size of the customer message,
  output size of an answer, call latencies, the traffic mix.
- CARD prices from models/ (Claude; Vega, kept for comparison).
- REAL-WORLD list prices checked by the user (to_verify.md, Dec 2026): Mistral
  models (USD, +10% EU regional inference) and Scaleway Paris infrastructure (EUR).
- ASSUMED values, marked "TO VERIFY": EUR/USD rate, observability and network
  costs, latency of search and rerank, shares of escalations and second rounds.

Run:  python3 src/design_cost.py  ->  results/design_cost_report.md (+ stdout)
"""
import json
import statistics

from checks import segment
from cost import PRICES, VEGA_EU_SURCHARGE, timed_out_calls
from load import RESULTS, load_replays, load_traces_a, logical_turns, user_message

# ---------------------------------------------------------------- model prices, $ per 1M tokens
CLAUDE = dict(PRICES["claude-sol-5"])
VEGA_EU = {k: (v * VEGA_EU_SURCHARGE if k in ("inp", "out", "read", "write") else v)
           for k, v in PRICES["mistral-vega-3"].items()}
# Mistral list prices (checked by the user, Dec 2026). EU regional inference +10%.
MISTRAL_EU_REGION = 1.10
LARGE4_EU = dict(inp=0.70 * MISTRAL_EU_REGION, read=0.07 * MISTRAL_EU_REGION,
                 out=2.10 * MISTRAL_EU_REGION)                                       # Mistral Large 4
SMALL_EU = dict(inp=0.15 * MISTRAL_EU_REGION, out=0.60 * MISTRAL_EU_REGION, read=None)  # Mistral Small 4 (no cached rate listed)
GUARD_EU = dict(inp=0.10 * MISTRAL_EU_REGION, out=0.10 * MISTRAL_EU_REGION, read=None)  # Ministral 3 3B
EMBED_EU = 0.10 * MISTRAL_EU_REGION                                                  # Mistral Embed
ANSWER_PRICES = {"small4": SMALL_EU, "large4": LARGE4_EU, "vega_eu": VEGA_EU, "claude": CLAUDE}

# ---------------------------------------------------------------- design assumptions
PREFIX_TOKENS = 1_500      # versioned rules prompt, the cacheable prefix
GUARD_PROMPT = 300         # classifier instructions
UNDERSTAND_OUT = 150       # JSON: intent, filters, CZ + EN keywords, exclusions
PASTE_CAP = 2_000          # giant pastes are cut to this many tokens, condensed once
BLURB_CHARS = 300          # candidates carry a shortened blurb
JUDGE_OUT = 150

# answer_cached: count the prompt-cache saving on the answer call. False for Mistral:
# the EU endpoint's cache hits aren't confirmed (V4), so the baseline is uncached and
# the saving is shown separately. True for Claude (caching is on its card).
DIRECTIONS = {
    "A lean":     dict(k=20, guard_llm=False, understand=False, rerank=False, answer="small4",
                       answer_cached=False, second=0.00, escalate=0.00, judge=0.00, ha=False),
    # escalate 5%: unverified "no match" answers + validator failures. Measured in the prototype
    # (results/prototype_report.md): Claude 2%, Vega replay 9%, of which 6 of 7 are translated
    # titles that JSON ids remove.
    "B balanced": dict(k=10, guard_llm=True, understand=True, rerank=True, answer="large4",
                       answer_cached=False, second=0.20, escalate=0.05, judge=0.02, ha=False),
    "C premium":  dict(k=15, guard_llm=True, understand=True, rerank=True, answer="claude",
                       answer_cached=True, second=0.30, escalate=0.00, judge=0.10, ha=True),
}
# B with other answer models, for comparison (V3: which model matches Vega is open)
B_VARIANTS = [("answer = Large 4, prompt cache hit on the prefix", "large4", True),
              ("answer = Small 4 (cheaper comparison)", "small4", False),
              ("answer = Vega card price, EU +20%, cached (step 6 first version)", "vega_eu", True)]

# ---------------------------------------------------------------- fixed costs per month
EUR_USD = 1.10             # TO VERIFY: exchange rate
# Two clouds, the same components. Prices in each cloud's currency; "usd" converts to USD.
CLOUDS = {
    # Scaleway Paris list prices, 730 h/month, before tax (checked by the user, Dec 2026;
    # Scaleway announced price changes from 1 Jan 2027). VMs, not a managed container service.
    "Scaleway Paris": dict(
        currency="€", usd=EUR_USD, checked=True,
        search=154.47,       # managed OpenSearch, 4 vCPU / 16 GB + 100 GB block storage (sizing TO VERIFY)
        app=81.90,           # 2 x PRO2-XXS (2 vCPU / 8 GB)
        redis_1=35.04,       # RED1-MICRO, 2 GB
        redis_3=74.46,       # three-node Redis
        rerank=81.90,        # PRO2-XS (4 vCPU / 16 GB)
        observability=81.90,  # TO VERIFY: not priced; one PRO2-XS VM for self-hosted Langfuse
        other=50.00),        # TO VERIFY: VM disks, load balancer, backups, network
    # AWS Frankfurt (eu-central-1), on-demand. ROUGH estimates, NOT checked (to_verify.md V26).
    # The employer's preferred cloud, and where most customers' environments are likely to be.
    "AWS Frankfurt": dict(
        currency="$", usd=1.0, checked=False,
        search=160.0,        # OpenSearch Service r6g.large.search (2 vCPU / 16 GB) + 100 GB gp3
        app=196.0,           # ECS Fargate, 2 tasks x (2 vCPU / 8 GB)
        redis_1=27.0,        # ElastiCache cache.t4g.small
        redis_3=80.0,        # three nodes
        rerank=140.0,        # EC2 m7g.xlarge (4 vCPU / 16 GB) for the cross-encoder
        observability=100.0,  # Langfuse on Fargate, or CloudWatch + X-Ray
        other=100.0),        # ALB, NAT gateway, WAF, data transfer, backups
}


def fixed_items(d, cloud):
    """{item: (price per month in the cloud's currency, also needed in phase 1?)}"""
    c = CLOUDS[cloud]
    items = {"search (OpenSearch)": (c["search"], False),
             "app compute": (c["app"], False),
             "Redis": (c["redis_3"] if d["ha"] else c["redis_1"], False),
             "observability": (c["observability"], True),   # phase 1 adds tracing too
             "network, LB, backups (allowance)": (c["other"], False)}
    if d["rerank"]:
        items["reranker compute"] = (c["rerank"], False)
    if d["ha"]:
        items["second search node (HA)"] = (c["search"], False)
    return items


GPUS = {"L4 24 GB": 575, "L40S 48 GB": 1_073, "H100 PCIe 80 GB": 2_093}  # EUR/month, Scaleway Paris
CATALOGUE_BOOKS = 500_000  # a realistic bookshop (the data has 100)
VOLUMES = [10_000, 100_000, 1_000_000]

# TO VERIFY: latency of steps that do not exist in the data, seconds (p50)
LAT_GUARD_RULES = 0.01
LAT_SEARCH = 0.15          # embed the query + hybrid search with filters
LAT_RERANK = 0.20          # cross-encoder over 50 candidates on CPU

TODAY = 0.0364   # Claude run 1, $ per request (results/cost_report.md)
PHASE1 = 0.0155  # Claude + no retries + caching + guard (results/cost_report.md)


# ---------------------------------------------------------------- measured anchors
def median(xs):
    return statistics.median(xs) if xs else float("nan")


def chars_per_token(run1):
    """Characters per token of tool results: new tool messages vs the growth of input tokens."""
    ratios = []
    for t in run1.values():
        turns = t["turns"]
        for a, b in zip(turns, turns[1:]):
            if b["turn"] != a["turn"] + 1:
                continue
            new = b["request"]["messages"][len(a["request"]["messages"]):]
            tool = [m for m in new if m.get("role") == "tool"]
            if not tool:
                continue
            chars = sum(len(m["content"] if isinstance(m["content"], str)
                            else json.dumps(m["content"], ensure_ascii=False)) for m in tool)
            grew = b["usage"]["input_tokens"] - a["usage"]["input_tokens"] - a["usage"]["output_tokens"]
            if grew > 0:
                ratios.append(chars / grew)
    return median(ratios)


def anchors():
    run1 = load_traces_a()["1"]
    segs = {rid: segment(t) for rid, t in run1.items()}
    cust = [rid for rid, s in segs.items() if s == "customer"]
    cpt = chars_per_token(run1)

    books = json.load(open(RESULTS / "catalogue.json", encoding="utf-8"))
    whole_catalogue = len(json.dumps(books, ensure_ascii=False)) / cpt
    book_tokens = []
    for b in books:
        if "blurb" not in b:      # b024, b032, b088: never opened with book_detail
            continue
        short = dict(b, blurb=b["blurb"][:BLURB_CHARS])
        book_tokens.append(len(json.dumps(short, ensure_ascii=False)) / cpt)

    last = {rid: logical_turns(t) for rid, t in run1.items()}
    first_in = [run1[r]["turns"][0]["usage"]["input_tokens"] for r in cust]
    final_out = [run1[r]["turns"][-1]["usage"]["output_tokens"] for r in cust]
    msg_tokens = [len(user_message(run1[r])) / cpt for r in cust]

    def call(t, n):
        return [c for c in t["turns"] if c["turn"] == n][-1]

    claude_final_lat = [call(run1[r], last[r])["latency_ms"] / 1000 for r in cust]
    vega_first, vega_final = [], []
    for r in load_replays():
        if r["model"] != "mistral-vega-3" or r["error"] or segs[r["request_id"]] != "customer":
            continue
        if r["turn"] == 1:
            vega_first.append(r["latency_ms"] / 1000)
        if r["turn"] == last[r["request_id"]] and r["response"]["finish_reason"] == "end":
            vega_final.append(r["latency_ms"] / 1000)

    n = len(run1)
    mix = {s: sum(v == s for v in segs.values()) / n for s in ("customer", "giant_paste", "scraper", "injection")}
    return dict(
        chars_per_token=cpt,
        whole_catalogue=whole_catalogue,
        tokens_per_candidate=median(book_tokens),
        msg_tokens=median(msg_tokens),
        today_first_call_input=median(first_in),
        answer_out=median(final_out),
        lat_claude_answer=median(claude_final_lat),
        lat_vega_understand=median(vega_first),
        lat_vega_answer=median(vega_final),
        mix=mix,
    )


# ---------------------------------------------------------------- cost per component
def llm(p, inp, out, cached=0):
    read = p["read"] if p.get("read") is not None else p["inp"]
    return ((inp - cached) * p["inp"] + cached * read + out * p["out"]) / 1e6


def components(d, a):
    """Cost per *customer* request of each component, $."""
    msg, cand = a["msg_tokens"], a["tokens_per_candidate"]
    ans_p = ANSWER_PRICES[d["answer"]]
    answer_in = PREFIX_TOKENS + msg + d["k"] * cand
    answer = llm(ans_p, answer_in, a["answer_out"], cached=PREFIX_TOKENS if d["answer_cached"] else 0)
    understand = llm(SMALL_EU, PREFIX_TOKENS + msg, UNDERSTAND_OUT) if d["understand"] else 0.0
    return {
        "guard: rules + rate limits": 0.0,
        "guard: small LLM classifier (Ministral 3 3B)": llm(GUARD_EU, GUARD_PROMPT + msg, 5) if d["guard_llm"] else 0.0,
        "understand the request (Small 4)": understand,
        "query embedding": msg * EMBED_EU / 1e6,
        "hybrid search + filters": 0.0,          # fixed cost only
        "rerank": 0.0,                           # fixed cost only (self-hosted)
        "answer call": answer,
        "second search round": d["second"] * (understand + msg * EMBED_EU / 1e6),
        "escalation to Claude": d["escalate"] * llm(CLAUDE, answer_in, a["answer_out"], cached=PREFIX_TOKENS),
        "validator + session store": 0.0,
        "LLM judge (sampled, Claude)": d["judge"] * llm(CLAUDE, answer_in + a["answer_out"], JUDGE_OUT,
                                                         cached=PREFIX_TOKENS),
    }


def per_request(d, a):
    """Average cost on the real traffic mix and a worst case, $."""
    rows = components(d, a)
    customer = sum(rows.values())
    paste_extra = llm(SMALL_EU, PASTE_CAP, UNDERSTAND_OUT)          # condensing a capped paste once
    guard_only = rows["guard: small LLM classifier (Ministral 3 3B)"]
    m = a["mix"]
    # abuse: B and C stop it at the guard; A's rules stop the scraper (rate limit),
    # injections go through the pipeline (the JSON contract limits what they can do)
    if d["guard_llm"]:
        abuse = (m["scraper"] + m["injection"]) * guard_only
    else:
        abuse = m["injection"] * customer
    avg = m["customer"] * customer + m["giant_paste"] * (customer + paste_extra) + abuse
    # worst case: capped paste, both search rounds, double-length answer, escalation, judged
    ans_p = ANSWER_PRICES[d["answer"]]
    big_in = PREFIX_TOKENS + PASTE_CAP + d["k"] * a["tokens_per_candidate"]
    worst = (guard_only + paste_extra + 2 * rows["understand the request (Small 4)"]
             + llm(ans_p, big_in, 2 * a["answer_out"])
             + (llm(CLAUDE, big_in, 2 * a["answer_out"], cached=PREFIX_TOKENS) if d["escalate"] else 0)
             + (llm(CLAUDE, big_in + 2 * a["answer_out"], JUDGE_OUT) if d["judge"] else 0))
    return rows, avg, worst


def latency(d, a):
    """p50 latency budget of a customer request, s. Measured calls are upper bounds."""
    parts = {"guard rules": LAT_GUARD_RULES}
    if d["understand"]:
        parts["understand (proxy: Vega turn 1)"] = a["lat_vega_understand"]
    parts["embed + search"] = LAT_SEARCH
    if d["rerank"]:
        parts["rerank"] = LAT_RERANK
    answer = a["lat_claude_answer"] if d["answer"] == "claude" else a["lat_vega_answer"]
    parts[f"answer ({d['answer']}{'' if d['answer'] == 'claude' else ', proxy: Vega answer'})"] = answer
    return parts


# ---------------------------------------------------------------- report
CZK_PER_USD = 23          # ASSUMPTION (rough exchange rate)
MARGINS = (0.25, 0.35)    # ASSUMPTION: typical bookshop margin per sale


def unit_economics():
    """Illustrative only: why quality dominates the cost question (understand_customer.md §1.3)."""
    prices = [b["price"] for b in json.load(open(RESULTS / "catalogue.json", encoding="utf-8"))]
    med = statistics.median(prices)
    cost_czk = TODAY * CZK_PER_USD
    lo, hi = (med * m for m in MARGINS)
    return ["## 10. Unit economics (illustrative; margin and exchange rate are ASSUMPTIONS)", "",
            "| quantity | value |", "|---|---|",
            f"| assistant cost per request today | ${TODAY:.4f} = {cost_czk:.2f} CZK (at {CZK_PER_USD} CZK/USD) |",
            f"| median catalogue price | {med:.0f} CZK |",
            f"| margin per sale ({MARGINS[0]:.0%}–{MARGINS[1]:.0%}) | {lo:.0f}–{hi:.0f} CZK |",
            f"| the assistant pays for itself if it causes a sale in | 1 of {lo / cost_czk:.0f}–{hi / cost_czk:.0f} requests |",
            f"| a 1 pp drop in conversion costs, per request | {lo / 100:.2f}–{hi / 100:.2f} CZK "
            f"(vs the whole assistant cost {cost_czk:.2f} CZK) |", "",
            "A cheaper setup that loses 1 percentage point of conversion loses more margin than the whole "
            "assistant costs today: quality can't be traded for cost."]


def main():
    a = anchors()
    names = list(DIRECTIONS)
    out = ["# Design cost and latency model (generated by src/design_cost.py)", "",
           "Calculator for the directions in design.md. **Not a measurement of the new design.** "
           "Inputs are measured from data/, card prices, real-world list prices checked in to_verify.md, "
           "or assumptions marked TO VERIFY.", "",
           "## 1. Measured anchors (customer requests, Claude run 1 unless stated)", "",
           "| anchor | value |", "|---|---|",
           f"| characters per token (tool results) | {a['chars_per_token']:.2f} |",
           f"| the whole 100-book catalogue as JSON, tokens | {a['whole_catalogue']:,.0f} |",
           f"| tokens per candidate book (metadata + {BLURB_CHARS}-char blurb) | {a['tokens_per_candidate']:.0f} |",
           f"| customer message, median tokens | {a['msg_tokens']:.0f} |",
           f"| today's first call input (system + tools + message), median | {a['today_first_call_input']:.0f} |",
           f"| answer output tokens, median | {a['answer_out']:.0f} |",
           f"| latency: Claude final-answer call, p50 | {a['lat_claude_answer']:.1f} s |",
           f"| latency: Vega turn-1 replay (planning), p50 | {a['lat_vega_understand']:.1f} s |",
           f"| latency: Vega final-answer replay, p50 | {a['lat_vega_answer']:.1f} s |",
           "| traffic mix | " + ", ".join(f"{k} {v:.0%}" for k, v in a["mix"].items()) + " |", "",
           "Measured latencies are upper bounds: those calls carried the whole agent-loop history.", ""]

    out += ["## 2. Directions", "", "| direction | answer model | prompt cache counted | candidates | guard LLM | "
            "understanding call | rerank | 2nd search round | escalation | LLM judge | HA infra |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, d in DIRECTIONS.items():
        yn = lambda x: "yes" if x else "no"
        out.append(f"| {n} | {d['answer']} | {yn(d['answer_cached'])} | {d['k']} | {yn(d['guard_llm'])} | "
                   f"{yn(d['understand'])} | {yn(d['rerank'])} | {d['second']:.0%} | {d['escalate']:.0%} | "
                   f"{d['judge']:.0%} | {yn(d['ha'])} |")
    out.append("")

    out += ["## 3. Variable cost per customer request, by component ($)", "",
            "| component | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    comp = {n: components(DIRECTIONS[n], a) for n in names}
    for k in comp[names[0]]:
        vals = [comp[n][k] for n in names]
        out.append(f"| {k} | " + " | ".join("–" if not v else ("<0.00001" if v < 1e-5 else f"{v:.5f}")
                                             for v in vals) + " |")
    out.append("")

    out += ["## 4. Per request on the real traffic mix, and the worst case", "",
            "| direction | average $/request | vs Claude today ($0.0364) | worst case $/request (cap) |",
            "|---|---|---|---|"]
    totals = {}
    for n in names:
        _, avg, worst = per_request(DIRECTIONS[n], a)
        totals[n] = avg
        out.append(f"| {n} | {avg:.5f} | {avg / TODAY - 1:+.0%} | {worst:.4f} |")
    for label, model, cached in B_VARIANTS:
        d = dict(DIRECTIONS["B balanced"], answer=model, answer_cached=cached)
        _, avg, _ = per_request(d, a)
        out.append(f"| B, {label} | {avg:.5f} | {avg / TODAY - 1:+.0%} | |")
    saving = (PREFIX_TOKENS * (LARGE4_EU["inp"] - LARGE4_EU["read"])) / 1e6
    out += ["", f"A full cache hit on the {PREFIX_TOKENS:,}-token prefix saves ${saving:.4f} per Large 4 answer "
            f"(${saving * 1000:.2f} per 1,000 answers). B's baseline is uncached; add the measured hit rate.",
            "", "Today the cost of one request ranges from $0.003 to $0.42 (no cap). A fixed pipeline "
            "with hard caps has a known worst case, which is what a price guarantee is built on.", ""]

    fixed_usd, extra_usd = {}, {}
    out += ["## 5. Fixed infrastructure, per month", ""]
    for cloud, c in CLOUDS.items():
        status = "list prices checked" if c["checked"] else "ROUGH estimates, not checked: to_verify V26"
        out += [f"### {cloud} ({status})", "",
                "| item | " + " | ".join(names) + " | also in phase 1 |", "|---|" + "---|" * len(names) + "---|"]
        fx = {n: fixed_items(DIRECTIONS[n], cloud) for n in names}
        all_items = []
        for n in names:
            all_items += [i for i in fx[n] if i not in all_items]
        for i in all_items:
            cells = [f"{c['currency']}{fx[n][i][0]:,.2f}" if i in fx[n] else "–" for n in names]
            shared = next(fx[n][i][1] for n in names if i in fx[n])
            out.append(f"| {i} | " + " | ".join(cells) + f" | {'yes' if shared else 'no'} |")
        for n in names:
            fixed_usd[cloud, n] = sum(v for v, _ in fx[n].values()) * c["usd"]
            extra_usd[cloud, n] = sum(v for v, s in fx[n].values() if not s) * c["usd"]
        out.append("| **total** | " + " | ".join(
            f"**{c['currency']}{sum(v for v, _ in fx[n].values()):,.2f}** (${fixed_usd[cloud, n]:,.0f})"
            for n in names) + " | |")
        out.append("")
    out += [f"USD at {EUR_USD} USD/EUR (TO VERIFY). Search sizing (16 GB RAM, 100 GB) is an assumption: "
            "index a representative sample and measure before committing.", ""]

    out += ["## 6. Total monthly cost including fixed infrastructure (USD)", "",
            "| cloud | direction | fixed/month | " + " | ".join(f"{v:,} req" for v in VOLUMES) + " |",
            "|---|---|---|" + "---|" * len(VOLUMES)]
    out.append("| – | Claude today | 0 | " + " | ".join(f"${TODAY * v:,.0f}" for v in VOLUMES) + " |")
    for cloud in CLOUDS:
        for n in names:
            cells = []
            for v in VOLUMES:
                total = fixed_usd[cloud, n] + totals[n] * v
                cells.append(f"${total:,.0f} ({total / (TODAY * v) - 1:+.0%})")
            out.append(f"| {cloud} | {n} | ${fixed_usd[cloud, n]:,.0f} | " + " | ".join(cells) + " |")
    out += ["", "At low volume the fixed infrastructure, not the LLM, dominates the bill.", ""]

    out += ["## 7. Break-even volumes (incremental fixed cost / per-request saving, USD)", "",
            "- vs today: all of the direction's fixed cost (the shop's current hosting costs are unknown, "
            "so counted as 0; if the new pipeline replaces some of them, the break-even drops).",
            "- vs phase 1: only the fixed cost phase 1 doesn't already pay (phase 1 adds tracing, "
            "so observability cancels).", "",
            "| cloud | direction | vs Claude today ($0.0364) | vs Claude + phase 1 fixes ($0.0155) |",
            "|---|---|---|---|"]
    for cloud in CLOUDS:
        for n in names:
            c1 = f"{fixed_usd[cloud, n] / (TODAY - totals[n]):,.0f} req/month" if TODAY > totals[n] else "never"
            c2 = (f"{extra_usd[cloud, n] / (PHASE1 - totals[n]):,.0f} req/month"
                  if PHASE1 > totals[n] else "never")
            out.append(f"| {cloud} | {n} | {c1} | {c2} |")
    out.append("")

    d = DIRECTIONS["B balanced"]
    rows = components(d, a)
    selfhostable = rows["answer call"] + rows["understand the request (Small 4)"] + \
        rows["guard: small LLM classifier (Ministral 3 3B)"] + rows["second search round"]
    embed_once = CATALOGUE_BOOKS * a["tokens_per_candidate"] * EMBED_EU / 1e6
    out += ["## 8. One-off cost and self-hosting", "",
            f"- Embedding a {CATALOGUE_BOOKS:,}-book catalogue once: about ${embed_once:,.0f} (then only changed books).",
            f"- Self-hosting would remove B's hosted spend on the answer, understanding and guard calls: "
            f"${selfhostable:.4f}/request. Escalation and judge stay hosted on both sides.", "",
            "| GPUs (Scaleway Paris, on demand) | EUR/month | break-even, 1 GPU | break-even, 2 GPUs |",
            "|---|---|---|---|"]
    for g, eur in GPUS.items():
        one = eur * EUR_USD / selfhostable
        out.append(f"| {g} | €{eur:,} | {one:,.0f} req/month | {2 * one:,.0f} req/month |")
    out += ["", "Whether the chosen model fits and meets the latency target on one GPU is not established: "
            "test the exact checkpoint, quantisation and serving settings first.", ""]

    out += ["## 9. Latency budget, p50 of a customer request (target <= ~5 s; first output <= ~1.5 s by streaming)", "",
            "| direction | steps | total p50 |", "|---|---|---|"]
    for n, d in DIRECTIONS.items():
        parts = latency(d, a)
        steps = "; ".join(f"{k} {v:.2f} s" for k, v in parts.items())
        out.append(f"| {n} | {steps} | **{sum(parts.values()):.1f} s** |")
    out += ["", "Mistral models use Vega's measured latency as a proxy (TO VERIFY). Step 5 measured the two-call "
            "workflow end to end: Claude p50 6.1 s / p90 7.8 s, Vega p50 1.8 s / p90 2.2 s (results/cost_report.md)."]

    out += ["", *unit_economics()]

    report = "\n".join(out) + "\n"
    (RESULTS / "design_cost_report.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
