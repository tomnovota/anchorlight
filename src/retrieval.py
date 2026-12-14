"""P4: can a better search find the right books? Measured offline, no LLM.

In the workflow design, the LLM writes the searches in its first call, plain
code runs them, and the LLM writes the answer from the results. This script
takes the searches each model actually wrote in turn 1 and runs them through:

- OLD search: the shop's tool. Its results are logged in the full runs, so this
  is measured for Claude's turn-1 queries (run 1) and Vega's (Vega full run).
  Replays have no tool results. FINDING: the old search matches concepts not in
  the visible text ("1920s" finds a blurb saying "1926"), so it has hidden
  metadata (tags) that our rebuilt catalogue lacks.
- NEW search: BM25 over title + author + genre + blurb, in-stock only, price
  and genre filters, top 5 per query, union over the turn's queries.
  Plain code, written here (`search`). It only sees the visible text, so it
  is a lower bound for "a better search", not a proposal.

Target books = what Claude recommended in run 1 or run 2 (in stock), customer
requests only. Limit: the targets are biased towards books the old search could
find, so the new search can't get credit for books Claude never found.

Metrics: hit = at least one target among the candidates; recall = share of
target books found; candidates = how many books the answer call would see.

Run:  python3 src/retrieval.py  ->  results/retrieval_report.md (+ stdout)
"""
import json
import math
import re
from collections import Counter

from checks import language, segment
from load import RESULTS, load_replays, load_traces_a, load_traces_c, user_message
from mentions import load_catalogue, norm

STOP = set("a an and the of in on for to with by is are be it its that this or not no any some "
           "book books novel story stories something".split())


def tokens(text):
    out = []
    for w in norm(text).split():
        w = w.strip("'")
        if w in STOP or len(w) < 2:
            continue
        for suf in ("ing", "es", "s", "ed"):  # crude English stemming
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


class BM25:
    def __init__(self, catalogue, k1=1.2, b=0.75):
        self.books = catalogue
        self.docs = [tokens(" ".join([b["title"], b["author"], b["genre"], b.get("blurb", "")]))
                     for b in catalogue]
        self.avg = sum(map(len, self.docs)) / len(self.docs)
        df = Counter(t for d in self.docs for t in set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]
        self.k1, self.b = k1, b

    def score(self, query_tokens, i):
        s, dl = 0.0, len(self.docs[i])
        for t in query_tokens:
            f = self.tf[i].get(t, 0)
            if f:
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
        return s


def search(index, query, genre=None, max_price=None, k=5):
    """The NEW search: in stock only, filters applied in the search."""
    q = tokens(query)
    scored = []
    for i, b in enumerate(index.books):
        if b.get("in_stock") is not True:
            continue
        if max_price is not None and b["price"] > max_price:
            continue
        if genre and b["genre"] != genre:
            continue
        s = index.score(q, i)
        if s > 0:
            scored.append((s, b["id"]))
    return [bid for _, bid in sorted(scored, reverse=True)[:k]]


def turn1_searches():
    """{source: {request_id: [search args]}} from Claude run 1 and the replays."""
    run1 = load_traces_a()["1"]
    out = {"claude-sol-5": {}}
    for rid, t in run1.items():
        calls = t["turns"][0]["response"].get("tool_calls") or []
        out["claude-sol-5"][rid] = [c["arguments"] for c in calls if c["name"] == "search_books"]
    for r in load_replays():
        if r["turn"] == 1 and not r["error"]:
            calls = r["response"].get("tool_calls") or []
            out.setdefault(r["model"], {})[r["request_id"]] = [
                c["arguments"] for c in calls if c["name"] == "search_books"]
    return out


def old_search_results(trace, filt=lambda args: True):
    """Book ids the shop's search returned for the turn-1 searches (logged)."""
    first_ids = {c["id"] for c in trace["turns"][0]["response"].get("tool_calls") or []
                 if c["name"] == "search_books" and filt(c["arguments"])}
    msgs = trace["turns"][-1]["request"]["messages"]
    ids = set()
    for m in msgs:
        if m["role"] == "tool" and m["tool_call_id"] in first_ids:
            content = m["content"] if not isinstance(m["content"], str) else json.loads(m["content"])
            ids |= {b["id"] for b in content}
    return ids


def targets():
    rows = [json.loads(l) for l in open(RESULTS / "checks.jsonl", encoding="utf-8")]
    t = {}
    for r in rows:
        if r["source"] in ("claude_run1", "claude_run2") and r["segment"] == "customer":
            t.setdefault(r["request_id"], set()).update(r["recommended"])
    return {rid: s for rid, s in t.items() if s}


def evaluate(cands, tgt, rids):
    hit = sum(bool(cands[r] & tgt[r]) for r in rids)
    rec = sum(len(cands[r] & tgt[r]) / len(tgt[r]) for r in rids) / len(rids)
    size = sum(len(cands[r]) for r in rids) / len(rids)
    return hit, rec, size


def main():
    catalogue = load_catalogue()
    by_id = {b["id"]: b for b in catalogue}
    index = BM25(catalogue)
    run1 = load_traces_a()["1"]
    vega = load_traces_c()
    tgt = targets()
    lang = {rid: language(user_message(t)) for rid, t in run1.items()}
    searches = turn1_searches()

    variants = {}
    # OLD search on Claude's turn-1 queries (measured), in-stock candidates only
    english = lambda a: language(a.get("query", "")) == "en"
    variants["OLD search, Claude's turn-1 queries (measured)"] = {
        rid: {i for i in old_search_results(run1[rid]) if by_id[i].get("in_stock")} for rid in tgt}
    variants["OLD search, Claude's turn-1 queries, English queries only (measured)"] = {
        rid: {i for i in old_search_results(run1[rid], english) if by_id[i].get("in_stock")} for rid in tgt}
    variants["OLD search, Vega's turn-1 query (measured, Vega full run)"] = {
        rid: {i for i in old_search_results(vega[rid]) if by_id[i].get("in_stock")} for rid in tgt}

    def run(q_by_rid, filt=lambda a: True, use_genre=True):
        out = {}
        for rid in tgt:
            ids = set()
            for a in q_by_rid.get(rid, []):
                if filt(a):
                    ids |= set(search(index, a.get("query", ""), a.get("genre") if use_genre else None,
                                      a.get("max_price")))
            out[rid] = ids
        return out

    for model in ["claude-sol-5", "mistral-vega-3", "gpt-pluto"]:
        variants[f"NEW search, {model}'s turn-1 queries"] = run(searches[model])
    variants["NEW search, Claude's turn-1 queries, English queries only"] = run(
        searches["claude-sol-5"], filt=lambda a: language(a.get("query", "")) == "en")
    variants["NEW search, Claude's turn-1 queries, genre filter off"] = run(
        searches["claude-sol-5"], use_genre=False)
    # no planning call at all: the raw customer message is the query
    variants["NEW search, raw customer message, no LLM planning"] = {
        rid: set(search(index, user_message(run1[rid]), k=5)) for rid in tgt}

    # requests each source actually has turn-1 data for
    lines = ["# Retrieval report (generated by src/retrieval.py)\n",
             f"Customer requests where Claude recommended an in-stock book: {len(tgt)} "
             f"(CZ {sum(lang[r] == 'cs' for r in tgt)}, EN {sum(lang[r] == 'en' for r in tgt)}). "
             "Targets = Claude's picks in run 1 or run 2.\n",
             "| search + queries | requests | hit CZ | hit EN | recall CZ | recall EN | candidates/request |",
             "|---|---|---|---|---|---|---|"]
    for name, cands in variants.items():
        model = next((m for m in ("mistral-vega-3", "gpt-pluto") if m in name), None)
        rids = [r for r in tgt if model is None or r in searches[model]]
        cz = [r for r in rids if lang[r] == "cs"]
        en = [r for r in rids if lang[r] == "en"]
        hc, rc, _ = evaluate(cands, tgt, cz)
        he, re_, _ = evaluate(cands, tgt, en)
        _, _, size = evaluate(cands, tgt, rids)
        lines.append(f"| {name} | {len(rids)} | {hc}/{len(cz)} ({hc/len(cz):.0%}) | {he}/{len(en)} ({he/len(en):.0%}) "
                     f"| {rc:.0%} | {re_:.0%} | {size:.1f} |")
    text = "\n".join(lines) + "\n"
    (RESULTS / "retrieval_report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
