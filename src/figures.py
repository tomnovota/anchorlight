"""Figures for the presentation (presentation/figures/*.svg).

Every number is computed here from data/ or from the other src/ modules, so the figures
change when the analysis changes. Needs matplotlib (requirements.txt); the rest of src/
uses only the standard library.

Colours (validated for colour-blind readers, all pairs): Claude = blue, Vega / Mistral =
orange, gpt-pluto = aqua. Claude run 2 (the noise floor) is a grey reference line.

Run:  .venv/bin/python src/figures.py
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import design_cost as dc  # noqa: E402
from bootstrap import cost_diffs, quality_diffs  # noqa: E402
from checks import language, segment  # noqa: E402
from cost import scenarios  # noqa: E402
from load import (ROOT, load_traces_a, load_traces_c, logical_turns, timed_out_calls,  # noqa: E402
                  tool_results, user_message)

OUT = ROOT / "presentation" / "figures"

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
# ordinal blue steps for "how sure we are": measured (dark) -> simulated -> modelled (light)
EVIDENCE = {"measured": "#0f4a96", "simulated": "#2370cd", "modelled": "#84b9f3"}

plt.rcParams.update({
    "svg.fonttype": "none",                      # keep text as text: crisp, takes the deck's font
    "font.family": "sans-serif",
    "font.sans-serif": ["Inter", "Helvetica Neue", "Arial", "DejaVu Sans"],
    "font.size": 13,
    "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.edgecolor": AXIS, "axes.linewidth": 1, "axes.grid": False,
    "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False, "figure.dpi": 100,
})


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.svg", bbox_inches="tight", transparent=True)
    plt.close(fig)
    print("wrote", f"presentation/figures/{name}.svg")


def hgrid(ax, axis="x"):
    ax.grid(axis=axis, color=GRID, linewidth=1)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------- 1. how the time was spent
def fig_timeline():
    # planned vs actual hours per step, from the table in solution_steps.md
    steps = [("1 Scan the files", 1, 1), ("2 Understand the customer", 2, 2),
             ("3 Data preparation", 1.5, 0.5), ("4 Quality checks + noise floor", 2, 2),
             ("5 Cost diagnosis + simulations", 2, 1.5), ("5b More offline measurements", 0, 1.5),
             ("6 Design + cost model", 1.5, 1.5), ("6b Offline prototype", 0, 1.5),
             ("6c AWS variant", 0, 0.5)]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    y = range(len(steps))[::-1]
    h = 0.36
    ax.barh([v + h / 2 for v in y], [s[1] for s in steps], height=h, color="#b6d5f8", label="planned")
    ax.barh([v - h / 2 for v in y], [s[2] for s in steps], height=h, color=BLUE, label="actual")
    ax.set_yticks(list(y), [s[0] for s in steps])
    ax.set_xlabel("hours")
    hgrid(ax)
    ax.legend(loc="lower right")
    ax.set_title(f"About {sum(s[2] for s in steps):.0f} h of analysis and design (planned "
                 f"{sum(s[1] for s in steps):.0f} h; extras added on the way)", loc="left", fontsize=13)
    save(fig, "timeline")


# ---------------------------------------------------------------- 2. where the money goes
def bill_by_slice(traces):
    out = {"customers, English": 0, "customers, Czech": 0, "3 pasted reading logs": 0,
           "scraper + injections": 0}
    for t in traces.values():
        s = segment(t)
        if s == "customer":
            key = "customers, Czech" if language(user_message(t)) == "cs" else "customers, English"
        elif s == "giant_paste":
            key = "3 pasted reading logs"
        else:
            key = "scraper + injections"
        out[key] += t["totals"]["cost_usd"]
    return out


def fig_bill():
    a = load_traces_a()
    bills = {"Claude (production)": bill_by_slice(a["1"]), "Vega (the shop's test)": bill_by_slice(load_traces_c())}
    colours = [BLUE, "#84b9f3", "#666666", "#b5b5b5"]
    fig, ax = plt.subplots(figsize=(9, 2.3))
    for i, (name, parts) in enumerate(bills.items()):
        left = 0
        total = sum(parts.values())
        for (k, v), c in zip(parts.items(), colours):
            ax.barh(1 - i, v, left=left, height=0.5, color=c, edgecolor="white", linewidth=2,
                    label=k if i == 0 else None)
            if v / total > 0.08:
                ax.text(left + v / 2, 1 - i, f"{v / total:.0%}", ha="center", va="center", fontsize=12,
                        color="white" if c in (BLUE, "#666666") else INK)
            left += v
        ax.text(left + 0.04, 1 - i, f"${total:.2f}", va="center", fontsize=13)
    ax.set_yticks([1, 0], list(bills))
    ax.set_xlabel("cost of the same 100 requests, $")
    ax.set_xlim(0, 4.2)
    hgrid(ax)
    ax.legend(ncol=4, loc="upper left", bbox_to_anchor=(0, -0.38), fontsize=11)
    save(fig, "bill")


# ---------------------------------------------------------------- 3. why Vega didn't halve the bill
def fig_czech_search():
    a = load_traces_a()
    runs = {"Claude": a["1"], "Vega": load_traces_c()}
    turns, empty = {}, {}
    for name, traces in runs.items():
        for lg in ("en", "cs"):
            cust = [t for t in traces.values() if segment(t) == "customer" and language(user_message(t)) == lg]
            turns[name, lg] = sum(logical_turns(t) for t in cust) / len(cust)
        # every search the model ran on customer requests, by the language of its query
        n = {"en": [0, 0], "cs": [0, 0]}
        for t in traces.values():
            if segment(t) != "customer":
                continue
            for tool, args, result in tool_results(t):
                if tool == "search_books":
                    q = n[language(args.get("query", ""))]
                    q[0] += 1
                    q[1] += result == []
        for lg in n:
            empty[name, lg] = (n[lg][1] / n[lg][0], n[lg][0])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.4), gridspec_kw={"wspace": 0.35})
    w = 0.36
    labels = {"en": "English requests", "cs": "Czech requests"}
    for i, (name, c) in enumerate([("Claude", BLUE), ("Vega", ORANGE)]):
        xs = [j + (i - 0.5) * w for j in range(2)]
        v1 = [turns[name, lg] for lg in ("en", "cs")]
        ax1.bar(xs, v1, width=w * 0.9, color=c, label=name)
        for x, v in zip(xs, v1):
            ax1.text(x, v + 0.15, f"{v:.1f}", ha="center", fontsize=12)
        v2 = [empty[name, lg][0] for lg in ("en", "cs")]
        ax2.bar(xs, v2, width=w * 0.9, color=c, label=name)
        for x, (v, n) in zip(xs, [empty[name, lg] for lg in ("en", "cs")]):
            ax2.text(x, v + 0.02, f"{v:.0%}", ha="center", fontsize=12)
    ax1.set_xticks(range(2), [labels[lg] for lg in ("en", "cs")])
    ax1.set_title("Model calls per customer request", loc="left", fontsize=13)
    ax1.set_ylim(0, 11)
    hgrid(ax1, "y")
    ax2.set_xticks(range(2), ["English queries", "Czech queries"])
    ax2.set_title("Searches that returned nothing", loc="left", fontsize=13)
    ax2.set_ylim(0, 1.12)
    ax2.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    hgrid(ax2, "y")
    ax1.legend(loc="upper left")
    save(fig, "czech_search")


# ---------------------------------------------------------------- 4. quality vs the noise floor
def fig_quality():
    names = {"vega": ("Vega, its own search loop", ORANGE, "o"),
             "replay:mistral-vega-3": ("Vega, given Claude's search results", ORANGE, "D"),
             "replay:gpt-pluto": ("gpt-pluto, given Claude's search results", AQUA, "s")}
    rows = quality_diffs()
    fig, axes = plt.subplots(1, 2, figsize=(10, 2.9), sharey=True, gridspec_kw={"wspace": 0.08})
    for ax, lg, title in [(axes[0], "cs", "Czech requests"), (axes[1], "en", "English requests")]:
        sel = [r for r in rows if r[1] == lg]
        for i, (src, _, n, (est, lo, hi), _) in enumerate(sel):
            label, c, m = names[src]
            y = len(sel) - 1 - i
            ax.plot([100 * lo, 100 * hi], [y, y], color=c, linewidth=2, solid_capstyle="round")
            ax.plot(100 * est, y, marker=m, markersize=9, color=c, markeredgecolor="white", markeredgewidth=2)
            ax.text(100 * hi + 2, y, f"{100 * est:+.0f} pp  (n={n})", va="center", fontsize=11, color=INK)
        ax.axvline(0, color=INK2, linewidth=1.5, linestyle=(0, (6, 4)))
        ax.text(1.5, -0.55, "← Claude vs itself (noise floor)", fontsize=10, color=INK2, va="center")
        ax.set_xlim(-8, 100)
        ax.set_ylim(-0.8, len(sel) - 0.6)
        ax.set_title(title, loc="left", fontsize=13)
        ax.set_xlabel("'we have nothing' where Claude found a book,\nvs Claude's own rate (pp, 95% interval)")
        hgrid(ax)
    axes[0].set_yticks(range(3), [names[s][0] for s in list(names)[::-1]])
    save(fig, "quality_noise_floor")


# ---------------------------------------------------------------- 5. cost per request, by how sure we are
def fig_cost_ladder():
    today = scenarios()[0][1]
    ci = dict(cost_diffs())
    a = dc.anchors()
    _, b_avg, _ = dc.per_request(dc.DIRECTIONS["B balanced"], a)
    rows = [("Claude today", today, None, "measured"),
            ("Vega in the same loop (the shop's test)", None, ci["Vega agent loop, today"], "measured"),
            ("Phase 1: Claude + quick fixes", None, ci["Claude + L1 + L2 + L3 guard"], "simulated"),
            ("Vega writing from Claude's candidates (EU)", None,
             ci["L4 workflow + L3 guard: mistral-vega-3 (EU hosting, +20%)"], "simulated"),
            ("Direction B: pipeline + Mistral Large 4", b_avg, None, "modelled")]
    fig, ax = plt.subplots(figsize=(10, 3.3))
    for i, (label, value, rel, kind) in enumerate(rows):
        y = len(rows) - 1 - i
        if rel:
            est, lo, hi = rel
            value = today * (1 + est)
            ax.plot([today * (1 + lo), today * (1 + hi)], [y, y], color=INK, linewidth=1.5)
        ax.barh(y, value, height=0.55, color=EVIDENCE[kind],
                hatch="//" if kind == "modelled" else None, edgecolor="white", linewidth=0)
        right = max(value, today * (1 + rel[2]) if rel else value)
        delta = "" if i == 0 else f"  ({value / today - 1:+.0%})"
        ax.text(right + 0.0007, y, f"${value:.4f}{delta}", va="center", fontsize=12)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows][::-1])
    ax.set_xlim(0, 0.05)
    ax.set_xlabel("$ per request on the real traffic mix (line = 95% interval)")
    hgrid(ax)
    handles = [matplotlib.patches.Patch(facecolor=c, hatch="//" if k == "modelled" else None,
                                        edgecolor="white", label=k) for k, c in EVIDENCE.items()]
    ax.legend(handles=handles, loc="lower right", title=None)
    save(fig, "cost_ladder")


# ---------------------------------------------------------------- 6. volume decides
def fig_breakeven():
    a = dc.anchors()
    d = dc.DIRECTIONS["B balanced"]
    _, b_avg, _ = dc.per_request(d, a)
    cloud = dc.CLOUDS["Scaleway Paris"]
    items = dc.fixed_items(d, "Scaleway Paris")
    b_fixed = sum(v for v, _ in items.values()) * cloud["usd"]
    obs = cloud["observability"] * cloud["usd"]          # phase 1 pays for tracing too
    vols = [1_000 * 1.1 ** k for k in range(0, 73)]
    lines = [("Claude today", lambda v: dc.TODAY * v, BLUE),
             ("Claude + phase 1 fixes", lambda v: obs + dc.PHASE1 * v, AQUA),
             ("Direction B (Scaleway)", lambda v: b_fixed + b_avg * v, ORANGE)]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for name, f, c in lines:
        ax.plot(vols, [f(v) for v in vols], color=c, linewidth=2, solid_capstyle="round")
        ax.text(vols[-1] * 1.08, f(vols[-1]), name, va="center", fontsize=12)
    for name, v, c, off, ha in [("B beats Claude today", b_fixed / (dc.TODAY - b_avg), BLUE, (-15, 35), "right"),
                                ("B beats phase 1", (b_fixed - obs) / (dc.PHASE1 - b_avg), AQUA, (15, -45), "left")]:
        y = b_fixed + b_avg * v
        ax.plot(v, y, "o", markersize=9, color=c, markeredgecolor="white", markeredgewidth=2, zorder=5)
        ax.annotate(f"{name}\nfrom ~{v / 1000:.0f}k requests/month", (v, y), xytext=off,
                    textcoords="offset points", ha=ha, fontsize=11, color=INK,
                    arrowprops=dict(arrowstyle="-", color=INK2, linewidth=1))
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("requests per month")
    ax.set_ylabel("total $ per month")
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: f"{v / 1e6:.0f}M" if v >= 1e6 else f"{v / 1e3:.0f}k"))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.grid(color=GRID, linewidth=1, which="major")
    ax.set_axisbelow(True)
    save(fig, "breakeven")


# ---------------------------------------------------------------- 7. a price guarantee needs a cap
def fig_price_guarantee():
    import json
    runs = [json.loads(l) for l in open(dc.RESULTS / "prototype_runs.jsonl", encoding="utf-8")]
    a = dc.anchors()
    _, _, cap = dc.per_request(dc.DIRECTIONS["B balanced"], a)
    today = sorted((r["cost_today"] for r in runs), reverse=True)
    proto = sorted((r["cost_estimate"] for r in runs), reverse=True)
    x = range(1, len(runs) + 1)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.axhline(cap, color=INK2, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.text(len(runs) + 1.5, cap, f"B's worst case (cap) ${cap:.3f}", va="center", fontsize=11, color=INK2)
    ax.plot(x, today, color=BLUE, linewidth=2, solid_capstyle="round")
    ax.plot(x, proto, color=ORANGE, linewidth=2, solid_capstyle="round")
    ax.text(45, today[44] / 1.4, "Claude today (billed)", va="top", fontsize=12)
    ax.text(45, proto[44] / 1.4, "prototype B (estimate)", va="top", fontsize=12)
    ax.annotate(f"pasted reading log: ${today[0]:.2f}", (1, today[0]), xytext=(18, -4),
                textcoords="offset points", fontsize=11, va="center")
    abuse = sum(r["segment"] in ("scraper", "injection") for r in runs)
    ax.annotate(f"{abuse} abuse requests end at the guard", (len(runs) - abuse / 2, proto[-1]),
                xytext=(-10, 28), textcoords="offset points", ha="right", fontsize=11,
                arrowprops=dict(arrowstyle="-", color=INK2, linewidth=1))
    ax.set_yscale("log")
    ax.set_xlim(0, len(runs) + 1)
    ax.set_xlabel("the 100 requests, most expensive first")
    ax.set_ylabel("$ per request")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:g}"))
    hgrid(ax, "y")
    save(fig, "price_guarantee")


# ================================================================ figures for the main deck (deck.html)
STEPS = [("1 Scan the files", 1, 1), ("2 Understand the customer", 2, 2),
         ("3 Data preparation", 1.5, 0.5), ("4 Quality checks + noise floor", 2, 2),
         ("5 Cost diagnosis + simulations", 2, 1.5), ("5b More offline measurements", 0, 1.5),
         ("6 Design + cost model", 1.5, 1.5), ("6b Offline prototype", 0, 1.5),
         ("6c AWS variant", 0, 0.5)]   # (step, planned h, actual h) from solution_steps.md


def fig_time_split():
    """Actual hours grouped by kind of work: how much came before the first experiment."""
    groups = [("Understand", ["1", "2"], "#0f4a96"),
              ("Prepare\ndata", ["3"], "#2370cd"),
              ("Measure, evaluate", ["4", "5", "5b"], "#84b9f3"),
              ("Design, prototype", ["6", "6b", "6c"], "#b5b5b5")]
    hours = [sum(s[2] for s in STEPS if s[0].split()[0] in ids) for _, ids, _ in groups]
    total = sum(hours)
    fig, ax = plt.subplots(figsize=(11, 2.3))
    left = 0
    for (name, _, c), h in zip(groups, hours):
        ax.barh(0, h, left=left, height=0.6, color=c, edgecolor="white", linewidth=3)
        dark = c in ("#0f4a96", "#2370cd")
        if h >= 1:
            ax.text(left + h / 2, 0, f"{name}\n{h:g} h", ha="center", va="center", fontsize=12,
                    color="white" if dark else INK, linespacing=1.25)
        else:   # too narrow for a label inside: put it below
            ax.annotate(f"{name.replace(chr(10), ' ')} {h:g} h", (left + h / 2, -0.3), xytext=(left + h / 2, -0.62),
                        ha="center", va="top", fontsize=11, color=INK,
                        arrowprops=dict(arrowstyle="-", color=INK2, linewidth=1))
        left += h
    first = hours[0] + hours[1]
    ax.annotate(f"first experiment after {first:g} h ({first / total:.0%} of the time)", (first, 0.33),
                xytext=(first, 0.75), ha="center", fontsize=12, color=INK,
                arrowprops=dict(arrowstyle="-|>", color=INK, linewidth=1.2))
    ax.set_xlim(0, total)
    ax.set_ylim(-0.9, 1.0)
    ax.axis("off")
    save(fig, "time_split")


def fig_traffic():
    """Share of the 100 requests vs share of Claude's bill, by kind of traffic."""
    run1 = load_traces_a()["1"]
    count = {k: 0 for k in bill_by_slice({})}
    for t in run1.values():
        s = segment(t)
        key = ("customers, Czech" if language(user_message(t)) == "cs" else "customers, English") \
            if s == "customer" else "3 pasted reading logs" if s == "giant_paste" else "scraper + injections"
        count[key] += 1
    bill = bill_by_slice(run1)
    colours = [BLUE, "#84b9f3", "#666666", "#b5b5b5"]
    fig, ax = plt.subplots(figsize=(10, 2.4))
    for y, (name, parts) in zip([1, 0], [("share of the 100 requests", count), ("share of Claude's bill", bill)]):
        total, left = sum(parts.values()), 0
        for (k, v), c in zip(parts.items(), colours):
            ax.barh(y, v / total, left=left, height=0.55, color=c, edgecolor="white", linewidth=2,
                    label=k if y == 1 else None)
            if v / total > 0.035:
                ax.text(left + v / total / 2, y, f"{v / total:.0%}", ha="center", va="center", fontsize=12,
                        color="white" if c in (BLUE, "#666666") else INK)
            left += v / total
    ax.set_yticks([1, 0], ["share of the 100 requests", "share of Claude's bill"])
    ax.set_xlim(0, 1)
    ax.xaxis.set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.legend(ncol=4, loc="upper left", bbox_to_anchor=(0, -0.05), fontsize=11)
    save(fig, "traffic")


def fig_timeouts():
    """Latency of every Claude run-1 call: the wall at 30 s is the client timeout."""
    run1 = load_traces_a()["1"]
    calls, failed = [], []
    for t in run1.values():
        bad = {id(c) for c in timed_out_calls(t)}
        for c in t["turns"]:
            (failed if id(c) in bad else calls).append(c["latency_ms"] / 1000)
    bins = [i * 1.5 for i in range(0, 25)]
    fig, ax = plt.subplots(figsize=(10, 3.0))
    ax.hist([calls, failed], bins=bins, stacked=True, color=[BLUE, ORANGE], edgecolor="white", linewidth=1.5,
            label=["call answered", "call hit the timeout, re-sent; still billed"])
    ax.axvline(30, color=INK2, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.text(30.4, ax.get_ylim()[1] * 0.92, "client timeout 30 s", fontsize=11, color=INK2, va="top")
    ax.set_xlabel("latency of one model call, s (Claude run 1, all 100 requests)")
    ax.set_ylabel("calls")
    hgrid(ax, "y")
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, 0.95))
    save(fig, "timeouts")


def fig_latency():
    """p50 and p90 end-to-end latency per customer request vs the targets."""
    import cost
    rows = {}
    for line in cost.latency().splitlines()[2:]:
        name, p50, p90, _ = [c.strip() for c in line.strip("|").split("|")]
        rows[name] = (float(p50[:-2]), float(p90[:-2]))
    show = [("Claude, today", "Claude agent loop, today"),
            ("Claude, without billed retries", "Claude agent loop, + L1 no timeout retries"),
            ("Vega, the shop's test", "Vega agent loop, today"),
            ("2-call workflow, Claude answers", "L4 workflow: claude-sol-5"),
            ("2-call workflow, Vega answers", "L4 workflow: mistral-vega-3")]
    fig, ax = plt.subplots(figsize=(10, 3.0))
    ax.axvspan(0, 5, color="#e8f1fc", zorder=0)
    ax.axvline(10, color=INK2, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.text(0.3, -0.45, "target p50 ≤ 5 s", fontsize=10, color=INK2, va="center")
    ax.text(10.4, -0.45, "target p90 ≤ 10 s", fontsize=10, color=INK2, va="center")
    for i, (label, key) in enumerate(show):
        y = len(show) - 1 - i
        p50, p90 = rows[key]
        ax.plot([p50, p90], [y, y], color=AXIS, linewidth=2, zorder=1)
        ax.plot(p50, y, "o", markersize=10, color=BLUE, markeredgecolor="white", markeredgewidth=2, zorder=2)
        ax.plot(p90, y, "D", markersize=9, color=ORANGE, markeredgecolor="white", markeredgewidth=2, zorder=2)
        ax.text(max(p90, 10) + 1, y, f"p50 {p50:.1f} s · p90 {p90:.1f} s", va="center", fontsize=11)
    ax.set_yticks(range(len(show)), [s[0] for s in show][::-1])
    ax.set_xlim(0, 52)
    ax.set_ylim(-0.75, len(show) - 0.4)
    ax.set_xlabel("seconds per customer request (● p50, ◆ p90)")
    hgrid(ax)
    save(fig, "latency")


def fig_query_writer():
    """Same search engine, different query writers: does the search return a right book?"""
    rows = {}
    for line in open(ROOT / "results" / "retrieval_report.md", encoding="utf-8"):
        if line.startswith("| OLD") or line.startswith("| NEW"):
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            pct = lambda s: int(s.split("(")[1].rstrip("%)")) / 100
            rows[c[0]] = (pct(c[2]), pct(c[3]))
    show = [("Claude writes the queries", rows["OLD search, Claude's turn-1 queries (measured)"], BLUE),
            ("Vega writes the queries", rows["OLD search, Vega's turn-1 query (measured, Vega full run)"], ORANGE),
            ("nobody: the raw customer message*", rows["NEW search, raw customer message, no LLM planning"], "#b5b5b5")]
    fig, ax = plt.subplots(figsize=(10, 3.0))
    w = 0.26
    for i, (label, (cs, en), c) in enumerate(show):
        xs = [0 + (i - 1) * w, 1 + (i - 1) * w]
        ax.bar(xs, [cs, en], width=w * 0.92, color=c, label=label)
        for x, v in zip(xs, [cs, en]):
            ax.text(x, v + 0.03, f"{v:.0%}", ha="center", fontsize=12)
    ax.set_xticks([0, 1], ["Czech requests (37)", "English requests (47)"])
    ax.set_ylim(0, 1.15)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_ylabel("first search finds\na book Claude chose")
    hgrid(ax, "y")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=11)
    ax.text(1.01, 0.12, "* my keyword rebuild of the search\n(the shop's search can't be re-run)",
            transform=ax.transAxes, fontsize=10, color=INK2)
    save(fig, "query_writer")


def fig_agreement():
    """Per request: how the answer's books compare with Claude run 1, by language."""
    import json
    rows = [json.loads(l) for l in open(ROOT / "results" / "checks.jsonl", encoding="utf-8")]
    ref = {r["request_id"]: set(r["recommended"]) for r in rows if r["source"] == "claude_run1"}
    sources = [("claude_run2", "Claude, run 2 (the noise floor)"),
               ("replay:mistral-vega-3", "Vega, given Claude's search results"),
               ("vega", "Vega, its own search loop (the shop's test)")]
    cats = [("the same books", "#0f4a96"), ("some of the same", "#84b9f3"),
            ("other books", "#d9d9d9"), ('"we have nothing"', "#c0392b")]
    fig, axes = plt.subplots(1, 2, figsize=(11, 2.8), sharey=True, gridspec_kw={"wspace": 0.16})
    for ax, lg, title in [(axes[0], "cs", "Czech requests"), (axes[1], "en", "English requests")]:
        for i, (src, label) in enumerate(sources):
            rs = [r for r in rows if r["source"] == src and r["segment"] == "customer" and r["lang"] == lg
                  and "named" in r and ref[r["request_id"]]]
            n = {k: 0 for k, _ in cats}
            for r in rs:
                a, b = set(r["recommended"]), ref[r["request_id"]]
                k = ('"we have nothing"' if r["empty"] else "the same books" if a == b
                     else "some of the same" if a & b else "other books")
                n[k] += 1
            y, left = len(sources) - 1 - i, 0
            for k, c in cats:
                v = n[k] / len(rs)
                ax.barh(y, v, left=left, height=0.6, color=c, edgecolor="white", linewidth=2,
                        label=k if (i == 0 and lg == "cs") else None)
                if v >= 0.08:
                    ax.text(left + v / 2, y, f"{v:.0%}", ha="center", va="center", fontsize=11,
                            color="white" if c in ("#0f4a96", "#c0392b") else INK)
                left += v
            ax.text(1.01, y, f"n={len(rs)}", va="center", fontsize=10, color=INK2)
        ax.set_xlim(0, 1)
        ax.set_title(title, loc="left", fontsize=13)
        ax.xaxis.set_visible(False)
        ax.spines["bottom"].set_visible(False)
    axes[0].set_yticks(range(len(sources)), [s[1] for s in sources][::-1])
    fig.legend(ncol=4, loc="upper left", bbox_to_anchor=(0.25, 0.02), fontsize=11)
    save(fig, "agreement")


def main():
    fig_time_split()
    fig_traffic()
    fig_timeouts()
    fig_latency()
    fig_query_writer()
    fig_agreement()
    fig_timeline()
    fig_bill()
    fig_czech_search()
    fig_quality()
    fig_cost_ladder()
    fig_breakeven()
    fig_price_guarantee()


if __name__ == "__main__":
    main()
