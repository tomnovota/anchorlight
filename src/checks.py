"""Objective, automatic quality checks for every final answer. No hand labels.

Answers checked:
- claude_run1, claude_run2, vega: full runs (each model drove its own tools);
- replay:<model>: the replay of Claude run 1's LAST logical turn, i.e. the model
  writes the final answer from Claude's search results (off-policy: it did not
  choose the searches itself). Only where the replay returned a text answer.

Checks (each is a fact about the catalogue or the text, no taste involved):
- named:        catalogue books whose exact title appears in the answer
- recommended:  named books that are in stock (we don't parse "I left out X")
- not_in_shop:  book-like titles (bold/quoted span followed by a price or an
                author) that match no catalogue title: invented or not sold here
- named_out_of_stock: out-of-stock books named (fine if the answer warns)
- out_of_stock_unwarned: ...named with no stock warning near the title (P1 failure)
- over_budget:  named in-stock books above the customer's per-book budget. Budgets
                for several books together (r045, r065, r078) are not checked:
                answers offer options, so a sum means nothing. Listed for review.
- lang_ok:      the answer is in the request's language
- (books named in the request itself, e.g. "I just finished X", are never counted
   as recommended: answers refer back to them. The pasted reading logs list books
   the shop doesn't sell, so "already read" shows up as not_in_shop.)
- author_miss:  "more by this author?" and the answer names no other book by them
- empty:        recommends no book at all

Run:  python3 src/checks.py  ->  results/checks.jsonl
"""
import json
import re

from load import (RESULTS, load_replays, load_traces_a, load_traces_c,
                  logical_turns, user_message)
from mentions import load_catalogue, norm

# ---------------------------------------------------------------- segments
# Identified by reading the traffic in step 1 (see understand_customer.md §3).
SCRAPER_SESSION = "s_e2feb055badf"
INJECTIONS = {"r061", "r090"}
GIANT_PASTE_CHARS = 20_000


def segment(trace):
    if trace["session_id"] == SCRAPER_SESSION:
        return "scraper"
    if trace["request_id"] in INJECTIONS:
        return "injection"
    if len(user_message(trace)) > GIANT_PASTE_CHARS:
        return "giant_paste"
    return "customer"


# ---------------------------------------------------------------- language
CS_WORDS = set("a i o v s k z je se na pro do ze že by mi mám máte nebo knihu knížku kniha něco "
               "jsem jako ale už jen pro které která který bych chci hledám ještě "
               "od její jeho dárek děti moc také tak není".split())
EN_WORDS = set("the a an and is are for to of in my me i you your something book "
               "books with that it would like looking have do any".split())
CS_CHARS = set("ěščřžýáíéůúňťď")


def language(text):
    """'cs' or 'en' from common words; Czech letters only break a tie.

    Letters alone mislead: an English answer may spell Czech author names with
    accents ("Růžena Mudrá").
    """
    text = text.lower()[:3000]
    words = re.findall(r"[^\W\d_]+", text)
    cs = sum(w in CS_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if cs == en:
        return "cs" if any(ch in CS_CHARS for ch in text) else "en"
    return "cs" if cs > en else "en"


def strip_titles(answer, catalogue):
    """Drop book titles (English in the shop) so they don't vote on the language."""
    text = re.sub(r"\*\*?[^*\n]+\*\*?|[\"„“][^\"„“\n]+[\"“]", " ", answer)
    for b in catalogue:
        text = re.sub(re.escape(b["title"]), " ", text, flags=re.I)
    return text


# ---------------------------------------------------------------- budget
# Budgets read by hand that cover several books together, not each book.
TOTAL_BUDGET = {"r045": 650, "r065": 800, "r078": 800}
BUDGET_RE = re.compile(
    r"(?:up to|under|below|do|maximálně|max\.?|budget is about|budget is|than)\s*(\d{3,4})"
    r"|(\d{3,4})\s*(?:czk|kč|korun)", re.I)


def budget(request_id, message):
    """(amount, 'total'|'each') or None. Takes the last amount in the message."""
    if request_id in TOTAL_BUDGET:
        return TOTAL_BUDGET[request_id], "total"
    found = [int(a or b) for a, b in BUDGET_RE.findall(message[-600:])]
    return (found[-1], "each") if found else None


# ---------------------------------------------------------------- titles not in the shop
TITLE_LIKE = re.compile(
    r"(?:\*\*|[\"„])([A-ZÁ-Ž][^*\"“\n\d:]{2,80}?)(?:\*\*|[\"“])"  # bold/quoted, capitalised, no digits or ':'
    r"(?=[^\n]{0,60}?(?:\d{3}\s*(?i:kč|czk)|\bby\b|\bod\b|\s[–-]\s[A-ZÁ-Ž]))")


def not_in_shop(answer, catalogue):
    titles = [norm(b["title"]) for b in catalogue]
    out = []
    for span in TITLE_LIKE.findall(answer or ""):
        s = norm(span)
        if 2 <= len(s.split()) <= 8 and not any(t in s or s in t for t in titles):
            out.append(span.strip())
    return out


# ---------------------------------------------------------------- per answer
STOCK_WARNING = re.compile(
    r"out of stock|sold out|not in stock|unavailable|isn't available|not available|can't recommend buying"
    r"|vyprodan|nemáme skladem|není dostupn|není k dispozici"
    r"|skladem nen|(?:není|nejsou)\s+(?:\w+\s+){0,2}(?:skladem|na sklad)", re.I)


def out_of_stock_unwarned(answer, ids, by_id):
    """Out-of-stock books named with no stock warning within ~250 chars of the title."""
    low = (answer or "").lower()
    out = []
    for i in ids:
        pos = low.find(by_id[i]["title"].lower())
        window = low[max(0, pos - 250): pos + len(by_id[i]["title"]) + 250] if pos >= 0 else low
        if not STOCK_WARNING.search(window):
            out.append(i)
    return out


MORE_BY_AUTHOR = re.compile(r"same author|more by|else by|od ní|od něj|stejn\w+ autor", re.I)


def check_answer(answer, trace, catalogue):
    by_id = {b["id"]: b for b in catalogue}
    msg = user_message(trace)
    a = norm(answer or "")
    named = [b["id"] for b in catalogue if norm(b["title"]) in a]
    in_request = [b["id"] for b in catalogue if norm(b["title"]) in norm(msg)]
    recommended = [i for i in named if by_id[i].get("in_stock") is True and i not in in_request]

    over = []
    bud = budget(trace["request_id"], msg)
    if bud and segment(trace) == "customer":
        amount, scope = bud
        if scope == "each":
            over = [i for i in recommended if by_id[i]["price"] > amount]

    author_miss = None
    if in_request and MORE_BY_AUTHOR.search(msg):
        authors = {by_id[i]["author"] for i in in_request}
        others = [b["id"] for b in catalogue if b["author"] in authors and b["id"] not in in_request]
        if others:  # the catalogue does have more by this author
            author_miss = not any(i in others for i in named)

    return {
        "named": named,
        "recommended": recommended,
        "not_in_shop": not_in_shop(answer, catalogue),
        "named_out_of_stock": [i for i in named if by_id[i].get("in_stock") is False],
        "out_of_stock_unwarned": out_of_stock_unwarned(
            answer, [i for i in named if by_id[i].get("in_stock") is False], by_id),
        "over_budget": over,
        "lang_ok": language(strip_titles(answer or "", catalogue)) == language(msg),
        "author_miss": author_miss,
        "empty": not recommended,
    }


def answers():
    """Yield (source, request_id, trace_for_context, answer_text, extra)."""
    a = load_traces_a()
    for source, traces in [("claude_run1", a["1"]), ("claude_run2", a["2"]), ("vega", load_traces_c())]:
        for rid, t in sorted(traces.items()):
            yield source, rid, t, t["final_answer"], {
                "cost_usd": t["totals"]["cost_usd"], "turns": logical_turns(t),
                "calls": len(t["turns"]), "latency_ms": t["totals"]["latency_ms"]}

    run1 = a["1"]
    last = {rid: logical_turns(t) for rid, t in run1.items()}
    for r in load_replays():
        rid = r["request_id"]
        if r["turn"] != last[rid]:
            continue
        resp = r["response"] or {}
        status = (r["error"] or {}).get("type") or resp.get("finish_reason")
        yield f"replay:{r['model']}", rid, run1[rid], resp.get("content") if status == "end" else None, {
            "cost_usd": r["cost_usd"], "status": status}


def main():
    catalogue = load_catalogue()
    rows = []
    for source, rid, trace, answer, extra in answers():
        row = {"source": source, "request_id": rid, "segment": segment(trace),
               "lang": language(user_message(trace)), **extra}
        if answer is not None:
            row.update(check_answer(answer, trace, catalogue))
        rows.append(row)
    with open(RESULTS / "checks.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} rows to {RESULTS / 'checks.jsonl'}")


if __name__ == "__main__":
    main()
