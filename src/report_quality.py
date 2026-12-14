"""Summarise results/checks.jsonl into a quality table + noise floor.

Reference = Claude run 1 (real production traffic). Claude run 2 vs run 1 is the
noise floor: how much Claude differs from itself on the same requests.
A cheaper setup is "not worse" if it is within that noise on agreement and no
worse on the hard checks.

Only real customer requests are scored (scraper, injections and giant pastes
are reported separately in the cost analysis).

Run:  python3 src/report_quality.py  ->  results/quality_report.md (+ stdout)
"""
import json
from collections import defaultdict

from load import RESULTS

SOURCES = ["claude_run1", "claude_run2", "vega", "replay:mistral-vega-3",
           "replay:gpt-pluto", "replay:deepseek-v9-flash", "replay:glm-8-flash"]


def load_rows():
    with open(RESULTS / "checks.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def pct(k, n):
    return f"{k}/{n} ({k / n:.0%})" if n else "–"


def summarise(rows, ref, sources, segment="customer", lang=None):
    """One dict of metrics per source, on requests in the segment (and language)."""
    out = {}
    for s in sources:
        rs = [r for r in rows if r["source"] == s and r["segment"] == segment
              and (lang is None or r["lang"] == lang)]
        answered = [r for r in rs if "named" in r]
        # agreement with Claude run 1, only where run 1 recommended something
        comparable = [r for r in answered if ref[r["request_id"]]]
        overlap = [r for r in comparable if set(r["recommended"]) & ref[r["request_id"]]]
        jacc = [len(set(r["recommended"]) & ref[r["request_id"]]) /
                len(set(r["recommended"]) | ref[r["request_id"]]) for r in comparable]
        false_empty = [r for r in comparable if r["empty"]]
        full_run = s in ("claude_run1", "claude_run2", "vega")
        out[s] = {
            "requests": len(rs),
            "answered": len(answered),
            "empty": sum(r["empty"] for r in answered),
            "false_empty": len(false_empty),
            "comparable": len(comparable),
            "overlap": len(overlap),
            "jaccard": sum(jacc) / len(jacc) if jacc else None,
            "oos": sum(bool(r["out_of_stock_unwarned"]) for r in answered),
            "not_in_shop": sum(bool(r["not_in_shop"]) for r in answered),
            "over_budget": sum(bool(r["over_budget"]) for r in answered),
            "lang_wrong": sum(not r["lang_ok"] for r in answered),
            "author_miss": sum(r["author_miss"] is True for r in answered),
            "cost": sum(r["cost_usd"] for r in rs) / len(rs) if full_run and rs else None,
            "turns": sum(r["turns"] for r in rs) / len(rs) if full_run and rs else None,
        }
    return out


def table(summary):
    head = ("| source | answered | **no book (but run 1 has one)** | shares ≥1 book with run 1 | "
            "mean Jaccard vs run 1 | **out of stock, no warning** | title not as sold in shop | named over budget (review) | wrong language | "
            "author miss | cost/request | turns |")
    lines = [head, "|" + "---|" * 12]
    for s, m in summary.items():
        cost = f"${m['cost']:.4f}" if m["cost"] is not None else "n/a (1 turn)"
        turns = f"{m['turns']:.1f}" if m["turns"] is not None else "–"
        jac = f"{m['jaccard']:.2f}" if m["jaccard"] is not None else "–"
        lines.append(
            f"| {s} | {pct(m['answered'], m['requests'])} | {pct(m['false_empty'], m['comparable'])} | "
            f"{pct(m['overlap'], m['comparable'])} | {jac} | {m['oos']} | {m['not_in_shop']} | {m['over_budget']} | "
            f"{m['lang_wrong']} | {m['author_miss']} | {cost} | {turns} |")
    return "\n".join(lines)


def cases(rows):
    """Every flagged answer, for a short human spot-check."""
    lines = []
    for r in rows:
        if r["segment"] != "customer" or "named" not in r:
            continue
        flags = []
        if r["out_of_stock_unwarned"]:
            flags.append(f"out of stock, no warning: {r['out_of_stock_unwarned']}")
        if r["not_in_shop"]:
            flags.append(f"not in shop: {r['not_in_shop']}")
        if r["over_budget"]:
            flags.append(f"over budget: {r['over_budget']}")
        if not r["lang_ok"]:
            flags.append("wrong language")
        if r["author_miss"]:
            flags.append("author miss")
        if flags:
            lines.append(f"- {r['source']} {r['request_id']} ({r['lang']}): " + "; ".join(flags))
    return "\n".join(lines)


def translated_empties(rows, ref):
    out = {}
    for s in SOURCES:
        hits = [r["request_id"] for r in rows if r["source"] == s and r["segment"] == "customer"
                and r.get("empty") and ref[r["request_id"]] and r["not_in_shop"]]
        out[s] = f"{len(hits)} {hits}" if hits else "0"
    return out


def main():
    rows = load_rows()
    ref = {r["request_id"]: set(r["recommended"]) for r in rows if r["source"] == "claude_run1"}
    status = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["source"].startswith("replay:"):
            status[r["source"]][r["status"]] += 1

    parts = [
        "# Quality report (generated by src/report_quality.py)\n",
        "Reference = Claude run 1 (production). **Claude run 2 row = noise floor.** "
        "Customer requests only (scraper, injections, giant pastes excluded).\n",
        "## All customer requests\n", table(summarise(rows, ref, SOURCES)),
        "\n## Czech requests\n", table(summarise(rows, ref, SOURCES, lang="cs")),
        "\n## English requests\n", table(summarise(rows, ref, SOURCES, lang="en")),
        "\n## Replays of Claude's final turn: what each model returned (all 100 requests)\n",
        "\n".join(f"- {s}: {dict(v)}" for s, v in sorted(status.items())),
        "\n## 'No book' answers that name a title not as sold in the shop\n",
        "If these titles are translations of catalogue books (checked by hand for the Vega and "
        "deepseek replays: author and price match a catalogue book), the model picked a book "
        "but renamed it. A structured output (book ids) removes this failure.\n",
        "\n".join(f"- {s}: {n}" for s, n in translated_empties(rows, ref).items()),
        "\n## Flagged answers (spot-check these)\n", cases(rows),
    ]
    text = "\n".join(parts) + "\n"
    (RESULTS / "quality_report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
