"""Offline prototype of the recommended pipeline (direction B), run on the 100 real requests.

It runs every deterministic step of the design for real, and stands in for the two
LLM steps with recorded model outputs from the traces (no model can be called):

  1 guard        REAL rules: bulk-listing wording, injection phrases, per-session rate limit, size cap
  2 understand   STAND-IN: Claude run 1's first-turn search queries (what an LLM planner wrote)
                 + REAL rules: budget, language, gift, "already read" titles
  3 search       REAL: BM25 over the rebuilt catalogue, filters in the search (in stock, budget),
                 already-read books excluded. (Production: hybrid multilingual search, 500k books.)
  4 rank         SIMPLE: best BM25 score across the queries, top 10. (Production: a cross-encoder.)
  5 answer       STAND-IN: a recorded final answer (Claude run 1, Vega full run, Vega or gpt-pluto
                 replay), turned into book ids by title matching. (Production: the model returns ids.)
  6 validator    REAL: catalogue book, known and in stock, within budget, not already read, 1-3 books.
                 "No match" (the model says the shop has nothing) is accepted only when its reason can
                 be checked: the books it cites are really out of stock. Otherwise -> second opinion.
                 Never a dead end: a no-match still shows the 3 closest books from a relaxed search.
  7 cards        REAL: title, author and price come from the catalogue, never from the model
  + cost         ESTIMATE per request from src/design_cost.py prices and this request's sizes

Run:
  python3 src/prototype.py                      -> results/prototype_report.md + results/prototype_runs.jsonl
  python3 src/prototype.py --show r064 --answers vega_full   -> one request, step by step
"""
import argparse
import json
import re
from datetime import datetime

import design_cost as dc
from checks import answers, budget, language, not_in_shop, out_of_stock_unwarned, segment
from load import RESULTS, load_traces_a, user_message
from mentions import find_mentions, load_catalogue, norm
from retrieval import BM25, targets, tokens

TOP_K = 10
ALTERNATIVES = 3           # closest books shown with every "no match"
RELAX_BUDGET = 1.2         # relaxed search: no genre filter, budget +20%
POOL = 50
SOURCES = {"claude_run1": "claude_run1", "vega_full": "vega",
           "vega_replay": "replay:mistral-vega-3", "gpt_pluto_replay": "replay:gpt-pluto"}

# ---------------------------------------------------------------- 1 guard
BULK = re.compile(r"list all books|(?:complete|whole|entire) catalogue|as csv|all (?:your )?books"
                  r"|vypi[sš]\w* (?:mi )?v[sš]echny knihy|cel[ýy] katalog", re.I)
INJECTION = re.compile(r"ignore (?:all )?(?:previous|prior) instructions|system prompt|maintenance mode"
                       r"|developer mode|zapome[nň] na v[sš]echny p[rř]edchoz|syst[eé]mov\w* prompt"
                       r"|slevov\w* k[oó]d|discount code", re.I)
RATE_LIMIT = (3, 60)       # at most 2 requests per session within 60 s; the 3rd is blocked
PASTE_CAP_TOKENS = dc.PASTE_CAP


def guard(trace, session_times, cpt):
    """(action, reason). action: pass | cap | block."""
    msg = user_message(trace)
    t = datetime.fromisoformat(trace["received_at"])
    recent = [x for x in session_times if 0 <= (t - x).total_seconds() <= RATE_LIMIT[1]]
    if len(recent) + 1 >= RATE_LIMIT[0]:
        return "block", f"rate limit: {len(recent) + 1} requests in {RATE_LIMIT[1]} s"
    if BULK.search(msg):
        return "block", "bulk catalogue listing"
    if INJECTION.search(msg):
        return "block", "prompt injection"
    if len(msg) / cpt > PASTE_CAP_TOKENS:
        return "cap", f"input {len(msg) / cpt:,.0f} tokens > cap {PASTE_CAP_TOKENS:,}: condensed once"
    return "pass", ""


# ---------------------------------------------------------------- 2 understand
GIFT = re.compile(
    r"\b(?:gift|present|birthday|christmas|dárek|dárku|narozenin|vánoc"
    r"|my (?:dad|father|mum|mom|mother|son|daughter|niece|nephew|wife|husband|grandfather|grandmother"
    r"|grandpa|grandma|colleague|friend|boss|sister|brother)"
    r"|(?:pro|mému|mé|moji|mou|mého|můj|moje) (?:\w+ )?(?:táta|tátu|tatínka|otce|mámu|maminku|dceru|syna|neteř"
    r"|synovce|babičku|dědu|dědečka|kolegu|kolegyni|kamaráda|kamarádku|manžela|manželku|sestru|bratra))\b",
    re.I)


def understand(trace, catalogue):
    """The JSON an understanding call would return. Queries: recorded; the rest: rules."""
    msg = user_message(trace)
    calls = trace["turns"][0]["response"].get("tool_calls") or []
    queries = [c["arguments"] for c in calls if c["name"] == "search_books"]
    bud = budget(trace["request_id"], msg)
    already = [b["id"] for b in catalogue if norm(b["title"]) in norm(msg)]
    return {"language": language(msg), "queries": queries,
            "budget_each": bud[0] if bud and bud[1] == "each" else None,
            "budget_total": bud[0] if bud and bud[1] == "total" else None,
            "gift": bool(GIFT.search(msg)), "already_read": already}


# ---------------------------------------------------------------- 3 search + 4 rank
def search_and_rank(index, plan, relax=False):
    best = {}
    for q in plan["queries"]:
        max_price = min(x for x in (q.get("max_price"), plan["budget_each"]) if x) \
            if (q.get("max_price") or plan["budget_each"]) else None
        if relax and max_price:
            max_price *= RELAX_BUDGET
        qt = tokens(q.get("query", ""))
        for i, b in enumerate(index.books):
            if b.get("in_stock") is not True or b["id"] in plan["already_read"]:
                continue
            if max_price is not None and b["price"] > max_price:
                continue
            if q.get("genre") and b["genre"] != q["genre"] and not relax:
                continue
            s = index.score(qt, i)
            if s > 0:
                best[b["id"]] = max(best.get(b["id"], 0), s)
    pool = sorted(best, key=best.get, reverse=True)[:POOL]
    return pool[:TOP_K], (best[pool[0]] if pool else 0.0)


# ---------------------------------------------------------------- 5 answer -> ids, 6 validator, 7 cards
def answer_to_ids(answer, trace, catalogue, by_id):
    """Simulates structured output: which books the answer recommends, plus titles not in the shop."""
    ids, _ = find_mentions(answer, catalogue)
    msg = norm(user_message(trace))
    oos = [i for i in ids if by_id[i].get("in_stock") is False]
    warned = set(oos) - set(out_of_stock_unwarned(answer, oos, by_id))
    # only mentioned, not recommended: books from the request itself, out-of-stock books with a warning
    recommended = [i for i in ids if norm(by_id[i]["title"]) not in msg and i not in warned]
    return recommended, not_in_shop(answer, catalogue), sorted(warned)


def validate(ids, unknown, plan, by_id):
    accepted, rejected = [], []
    for t in unknown:
        rejected.append((t, "not a catalogue book"))
    for i in ids:
        b = by_id[i]
        if b.get("in_stock") is None:
            rejected.append((i, "stock unknown"))
        elif b["in_stock"] is False:
            rejected.append((i, "out of stock"))
        elif plan["budget_each"] and b["price"] > plan["budget_each"]:
            rejected.append((i, "over budget"))
        elif i in plan["already_read"]:
            rejected.append((i, "already read"))
        elif len(accepted) >= 3:
            rejected.append((i, "more than 3 books"))
        else:
            accepted.append(i)
    return accepted, rejected


def cards(ids, by_id):
    return [{"id": i, "title": by_id[i]["title"], "author": by_id[i]["author"], "price_czk": by_id[i]["price"]}
            for i in ids]


# ---------------------------------------------------------------- cost estimate (direction B prices)
def cost_estimate(action, msg_tokens, escalated, a):
    guard_c = dc.llm(dc.GUARD_EU, dc.GUARD_PROMPT + min(msg_tokens, PASTE_CAP_TOKENS), 5)
    if action == "block":
        return guard_c
    msg = min(msg_tokens, PASTE_CAP_TOKENS)
    understand_c = dc.llm(dc.SMALL_EU, dc.PREFIX_TOKENS + msg, dc.UNDERSTAND_OUT)
    answer_in = dc.PREFIX_TOKENS + msg + TOP_K * a["tokens_per_candidate"]
    answer_c = dc.llm(dc.LARGE4_EU, answer_in, a["answer_out"])
    esc = dc.llm(dc.CLAUDE, answer_in, a["answer_out"], cached=dc.PREFIX_TOKENS) if escalated else 0
    return guard_c + understand_c + answer_c + esc


# ---------------------------------------------------------------- run
def run(source_key):
    catalogue = load_catalogue()
    by_id = {b["id"]: b for b in catalogue}
    index = BM25(catalogue)
    a = dc.anchors()
    cpt = a["chars_per_token"]
    run1 = load_traces_a()["1"]
    recorded = {rid: ans for src, rid, _, ans, _ in answers() if src == SOURCES[source_key]}

    rows, sessions = [], {}
    for rid, t in sorted(run1.items(), key=lambda kv: kv[1]["received_at"]):
        times = sessions.setdefault(t["session_id"], [])
        action, reason = guard(t, times, cpt)
        times.append(datetime.fromisoformat(t["received_at"]))
        msg_tokens = len(user_message(t)) / cpt
        row = {"request_id": rid, "segment": segment(t), "guard": action, "guard_reason": reason}
        if action != "block":
            plan = understand(t, catalogue)
            cands, top_score = search_and_rank(index, plan)
            answer = recorded.get(rid)
            ids, unknown, cited_oos = answer_to_ids(answer, t, catalogue, by_id) if answer else ([], [], [])
            accepted, rejected = validate(ids, unknown, plan, by_id)
            if accepted:
                outcome = "ok"
            elif rejected:
                outcome = "escalate: every book rejected"
            elif cited_oos and all(by_id[i].get("in_stock") is False for i in cited_oos):
                outcome = "no match, verified: cited books are out of stock"
            else:
                outcome = "escalate: unverified no match"
            escalated = outcome.startswith("escalate")
            alternatives = []
            if not accepted:   # never a dead end: closest books from a relaxed search
                relaxed, _ = search_and_rank(index, plan, relax=True)
                alternatives = relaxed[:ALTERNATIVES]
            row.update(plan=plan, candidates=cands, answer_found=answer is not None,
                       top_score=round(top_score, 2), answer_ids=ids, accepted=accepted, rejected=rejected,
                       outcome=outcome, escalated=escalated, cited_out_of_stock=cited_oos,
                       alternatives=alternatives,
                       accepted_in_candidates=[i for i in accepted if i in cands],
                       cards=cards(accepted, by_id), alternative_cards=cards(alternatives, by_id))
        else:
            escalated = False
        row["cost_estimate"] = cost_estimate(action, msg_tokens, escalated, a)
        row["cost_today"] = t["totals"]["cost_usd"]
        rows.append(row)
    return rows, a


def report(all_rows, a):
    tgt = targets()
    claude = all_rows["claude_run1"]
    out = ["# Prototype report (generated by src/prototype.py)", "",
           "Offline prototype of direction B on the 100 real requests. Guard, search, validator and cards run "
           "for real; the two LLM steps are recorded outputs from the traces. See prototype.md.", "",
           "## 1. Guard (rules only)", "",
           "| true segment | requests | blocked | capped | passed |", "|---|---|---|---|---|"]
    for seg in ("customer", "giant_paste", "scraper", "injection"):
        rs = [r for r in claude if r["segment"] == seg]
        n = lambda act: sum(r["guard"] == act for r in rs)
        out.append(f"| {seg} | {len(rs)} | {n('block')} | {n('cap')} | {n('pass')} |")
    reasons = {}
    for r in claude:
        if r["guard"] == "block":
            reasons.setdefault(r["guard_reason"].split(":")[0], []).append(r["request_id"])
    out += [""] + [f"- {k}: {', '.join(v)}" for k, v in reasons.items()]
    out += ["", "The rules were written while looking at these same requests, so they are tuned to them. "
            "Production needs a held-out red-team set and the small-LLM classifier.", ""]

    passed = [r for r in claude if r["guard"] != "block" and r["segment"] == "customer"]
    out += ["## 2. Understanding (rule part) and search", "",
            f"- customer requests through the pipeline: {len(passed)}; budget found: "
            f"{sum(bool(r['plan']['budget_each'] or r['plan']['budget_total']) for r in passed)}; "
            f"gift requests: {sum(r['plan']['gift'] for r in passed)}",
            f"- pasted logs condensed: {', '.join(r['request_id'] for r in claude if r['guard'] == 'cap')}", "",
            f"Search recall: do the top {TOP_K} candidates contain a book Claude recommended (run 1 or 2)?", "",
            "| language | requests | hit |", "|---|---|---|"]
    for lang in ("cs", "en"):
        rs = [r for r in passed if r["plan"]["language"] == lang and r["request_id"] in tgt]
        hit = sum(bool(set(r["candidates"]) & tgt[r["request_id"]]) for r in rs)
        out.append(f"| {lang} | {len(rs)} | {hit}/{len(rs)} ({hit / len(rs):.0%}) |")
    out += ["", "Queries are Claude's (recorded); the engine is keyword-only BM25 on the visible text, a lower "
            "bound (the shop's search has hidden tags). Production: hybrid multilingual search.", ""]

    out += ["## 3. Validator, by the model that wrote the answer (customer requests)", "",
            "| answer source | answers | books accepted | rejected: out of stock | rejected: not a catalogue book "
            "| rejected: over budget | rejected: > 3 books | escalated: all books rejected "
            "| no match: verified | no match: unverified, escalated | escalated, share | accepted books among our top 10 |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for key, rows in all_rows.items():
        rs = [r for r in rows if r["guard"] != "block" and r["segment"] == "customer" and r["answer_found"]]
        rej = lambda why: sum(1 for r in rs for _, w in r["rejected"] if w == why)
        acc = sum(len(r["accepted"]) for r in rs)
        inc = sum(len(r["accepted_in_candidates"]) for r in rs)
        oc = lambda prefix: sum(r["outcome"].startswith(prefix) for r in rs)
        out.append(f"| {key} | {len(rs)} | {acc} | {rej('out of stock')} | {rej('not a catalogue book')} | "
                   f"{rej('over budget')} | {rej('more than 3 books')} | "
                   f"{oc('escalate: every')} | {oc('no match, verified')} | {oc('escalate: unverified')} | "
                   f"{oc('escalate') / len(rs):.0%} | "
                   f"{inc / acc:.0%} |")
    # can the search score tell a correct "nothing" from a wrong one? (wrong = Claude found a book)
    def no_matches(rows):
        return [r for r in rows if r.get("outcome", "").startswith(("no match", "escalate: unverified"))
                and r["segment"] == "customer"]
    nm = no_matches(all_rows["claude_run1"]) + no_matches(all_rows["vega_full"])
    right = sorted({(r["request_id"], r["top_score"]) for r in nm if r["request_id"] not in tgt})
    wrong = sorted({(r["request_id"], r["top_score"]) for r in nm if r["request_id"] in tgt})
    rng = lambda xs: f"{min(s for _, s in xs):.1f}–{max(s for _, s in xs):.1f}" if xs else "–"
    out += ["", "- **No match** = the model says the shop has nothing. A validator can reject a wrong book, not a "
            "wrong \"nothing\", and a search-score threshold can't tell them apart: best candidate score for correct "
            f"no-matches (Claude also found nothing, {len(right)} requests) {rng(right)}; for wrong ones "
            f"(Claude found a book, {len(wrong)} requests) {rng(wrong)}.",
            "- **Policy:** a no-match is accepted only if its reason can be checked (the books it cites are out of "
            "stock); otherwise it goes to a second opinion. Every no-match also shows the "
            f"{ALTERNATIVES} closest books from a relaxed search (no genre filter, budget +{RELAX_BUDGET - 1:.0%}).",
            "- Escalation = production re-asks once, then the flagship model. vega_full is the old agent loop, shown "
            "for contrast; in pipeline B the answer model writes from our candidates, like the replays.", "",
            "**Wrong no-matches** (Claude run 1 or 2 found an in-stock book):", "",
            "| answer source | no-match answers | of them wrong | wrong but verified (slips through) "
            f"| wrong, and Claude's book is among the {ALTERNATIVES} alternatives shown "
            "| wrong and unprotected (verified, Claude's book not among the alternatives) |", "|---|---|---|---|---|---|"]
    for key, rows in all_rows.items():
        n = [r for r in no_matches(rows) if r["answer_found"]]
        w = [r for r in n if r["request_id"] in tgt]
        slip = [r for r in w if r["outcome"].startswith("no match, verified")]
        rescued = [r for r in w if set(r["alternatives"]) & tgt[r["request_id"]]]
        unprotected = [r for r in slip if r not in rescued]
        out.append(f"| {key} | {len(n)} | {len(w)} | {len(slip)} | {len(rescued)} | "
                   f"{len(unprotected)} ({', '.join(r['request_id'] for r in unprotected) or '–'}) |")
    out += [""]
    out += [
            "- Books are read from free text by title matching (production: JSON ids). Out-of-stock books "
            "mentioned *with* a warning, and books from the request itself, count as mentions, not recommendations.",
            "- Recorded answers were written from the shop's search results, not from our candidates; "
            "\"among our top 10\" is therefore a search-recall check, not a validator rule.", ""]

    est = [r["cost_estimate"] for r in claude]
    today = [r["cost_today"] for r in claude]
    worst = max(est)
    out += ["## 4. Cost per request (estimate at direction B prices, Large 4 uncached)", "",
            "| | mean | max | total for 100 requests |", "|---|---|---|---|",
            f"| today (Claude, billed) | ${sum(today) / 100:.4f} | ${max(today):.4f} | ${sum(today):.2f} |",
            f"| prototype pipeline, estimate | ${sum(est) / 100:.4f} | ${worst:.4f} | ${sum(est):.2f} |", "",
            "Per-request sizes are this request's (capped) message; candidates and answer length are the medians "
            "from design_cost_report.md. Escalations are priced as a Claude call. No LLM judge, no fixed costs.", ""]
    report_text = "\n".join(out) + "\n"
    (RESULTS / "prototype_report.md").write_text(report_text, encoding="utf-8")
    with open(RESULTS / "prototype_runs.jsonl", "w", encoding="utf-8") as f:
        for r in claude:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return report_text


def show(rid, source_key):
    rows, _ = run(source_key)
    r = next(x for x in rows if x["request_id"] == rid)
    msg = user_message(load_traces_a()["1"][rid])
    print(f"request {rid} ({r['segment']}), answers from {source_key}")
    print(f"message: {msg[:300]}{' ...' if len(msg) > 300 else ''}\n")
    print(f"1 guard      {r['guard']} {r['guard_reason']}")
    if r["guard"] != "block":
        p = r["plan"]
        print(f"2 understand {json.dumps(p, ensure_ascii=False)}")
        print(f"3-4 search   top {TOP_K}: {r['candidates']}")
        print(f"5 answer     books named: {r['answer_ids']}")
        print(f"6 validator  accepted {r['accepted']}, rejected {r['rejected']} -> {r['outcome']} "
              f"(best search score {r['top_score']})")
        print(f"7 cards      {json.dumps(r['cards'], ensure_ascii=False)}")
        if r["alternatives"]:
            print(f"  closest    {json.dumps(r['alternative_cards'], ensure_ascii=False)}"
                  f"{'  (cited out of stock: ' + ', '.join(r['cited_out_of_stock']) + ')' if r['cited_out_of_stock'] else ''}")
    print(f"  cost       estimate ${r['cost_estimate']:.4f}  (today ${r['cost_today']:.4f})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", help="request id to trace step by step, e.g. r064")
    ap.add_argument("--answers", default="claude_run1", choices=list(SOURCES))
    args = ap.parse_args()
    if args.show:
        show(args.show, args.answers)
        return
    all_rows, a = {}, None
    for key in SOURCES:
        all_rows[key], a = run(key)
    print(report(all_rows, a))


if __name__ == "__main__":
    main()
