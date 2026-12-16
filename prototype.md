# Prototype: the recommended pipeline, run offline on the real requests

## 1. What it is

A small Python program, [src/prototype.py](src/prototype.py), that runs the 100 real requests from the traces through the **steps of the recommended design (direction B, [design.md](design.md))**, one step after another, and records what each step did.

It is **not** a working assistant. There is no live model behind it: the models in the task are pseudonyms, and the analysis rule is "no live API calls". So:

- **The steps without an LLM run for real:** the guard, the search with filters, the validator and the product cards.
- **The two LLM steps are replaced by what models already wrote in the traces:**
  - **understanding the request:** Claude's first search queries stand in for the JSON a small model would return;
  - **writing the answer:** the recorded final answer of Claude, Vega or gpt-pluto. Its book titles are turned into catalogue ids, which is what structured output would return directly.

**What it's for:** to check that the design's deterministic parts do what the design claims, on real traffic, before anyone pays for models or infrastructure. It also gives a step-by-step trace of a single request that can be shown live.

## 2. How to run it

```bash
python3 src/prototype.py                                   # all 100 requests → results/prototype_report.md, results/prototype_runs.jsonl
python3 src/prototype.py --show r064 --answers vega_full   # one request, step by step
python3 src/prototype.py --show r001 --answers gpt_pluto_replay
python3 src/prototype.py --show r052                       # the scraper, blocked by the rate limit
python3 src/prototype.py --show r015                       # a verified "no match" (the only mushroom guide is out of stock) + closest books
```

`--answers` chooses whose recorded answer plays the answer model: `claude_run1` (default), `vega_full`, `vega_replay` or `gpt_pluto_replay`. Plain Python, no new dependencies; it reuses `src/checks.py`, `src/retrieval.py`, `src/mentions.py` and the prices in `src/design_cost.py`. It's part of `./run_all.sh`.

## 3. The steps, and what is real in each

| # | Step | In the prototype | Real or stand-in |
|---|---|---|---|
| 1 | **Guard** | Rules: bulk-listing wording, injection phrases, at most 2 requests per session in 60 s, input over 2,000 tokens is capped | Real (rules only) |
| 2 | **Understand** | Claude run 1's first-turn search queries + rules for budget, language, gift and "already read" titles | Queries: stand-in. Rules: real |
| 3 | **Search** | BM25 over the 100-book catalogue rebuilt from the traces; in-stock and budget filters in the search; already-read books excluded | Real, but keyword-only |
| 4 | **Rank** | Best BM25 score across the queries; top 10 go to the answer step | Simplified |
| 5 | **Answer** | A recorded final answer → book ids by title matching; titles that match no catalogue book are kept as "not a catalogue book" | Stand-in |
| 6 | **Validator** | Each book: known stock, in stock, within budget, not already read, at most 3. All books rejected → escalate. **"No match": accepted only if the books it cites really are out of stock, otherwise escalated; it always shows the 3 closest books from a relaxed search** | Real |
| 7 | **Cards** | Title, author and price taken from the catalogue, never from the answer text | Real |
| + | **Cost** | Per-request estimate at direction B prices (Mistral Large 4 uncached, Small 4, Ministral 3 3B; Claude for escalations), from this request's message size | Estimate |

## 4. What it shows (results/prototype_report.md)

| Claim in the design | What the prototype found on the 100 requests |
|---|---|
| A guard stops abuse before any LLM call (E6) | **All 8 abuse requests stopped, 0 of 89 customers blocked:** 4 scraper requests by bulk-listing wording, 2 by the rate limit, 2 injections. The 3 pasted logs are capped, not blocked |
| Structured output + validator removes wrong books (E5) | **gpt-pluto:** its 18 out-of-stock recommendations are rejected. **Vega replay:** its 8 translated titles fail as "not a catalogue book" (with JSON ids they couldn't occur). **Vega full run, r064:** the 3 titles from the customer's own reading log are rejected (the shop doesn't sell them). **Claude:** 4 answers trimmed to 3 books, 2 over-budget books removed |
| Titles, prices and stock come from the catalogue | Every card is built from `results/catalogue.json` |
| Cost becomes predictable | Mean **$0.0039/request** (today $0.0364). The pasted logs cost $0.30–$0.42 each today; estimated at **$0.006**. Only 2 requests (unverified "no match" answers sent for a second opinion) would cost more than today |
| **New finding:** a validator can't catch a wrong "we have nothing" (E8) | Claude says "no match" in 7 of 89 requests (no poetry, no chess books, the only match is out of stock). Vega's old loop says it in 28, and 23 of those are wrong. **A search score can't tell right from wrong** (3.1–4.9 vs 0.0–11.0). The policy that works ([design.md](design.md) §3a): a checkable reason (cited books really out of stock) → 5 of Claude's 7 verified; the rest get a second opinion; the 3 closest books are always shown. **Only 1 of 26 wrong "nothing" answers across all sources gets past all three** (r077, Vega's old loop). Escalations: Claude 2%, Vega replay 9% (mostly translated titles), so B's escalation budget is 5% |
| Search recall with an LLM writing the queries | Top 10 candidates contain a book Claude recommended in **65% of Czech and 81% of English** requests, with keyword-only BM25. That's a lower bound: the shop's search has hidden tags (r001: "1920s" doesn't match "1926") |
| Gift requests can be recognised | 14 of 89 customer requests, spot-checked |

**What it doesn't show:**
- how good the new model's answers are: no Mistral answers exist in the data;
- real multilingual search recall;
- real latency.

Those are the gates of phases 2 and 3 in [design.md](design.md) §6.

## 5. How it differs from the solution the bookshop would run

| Area | Prototype | Production (direction B) |
|---|---|---|
| **Understanding** | Claude's recorded queries + regex rules | One Mistral Small 4 call → validated JSON (intent, filters, CZ + EN keywords, already read, gift, recipient); condenses pasted logs |
| **Answer** | A recorded answer from the traces, titles matched to ids afterwards | One Mistral Large 4 call that **returns ids** from the candidate list (JSON schema), with a short reason in the customer's language, or `no_match_reason` |
| **Catalogue** | 100 books rebuilt from tool outputs, a JSON file | ~500k books from the shop's database, synced continuously (stock, prices) |
| **Search** | BM25 on visible text in Python, recomputed per query | Managed OpenSearch: keyword + multilingual vectors (Mistral Embed) + the shop's tags; filters in the index |
| **Ranking** | Best BM25 score | Cross-encoder on a CPU VM, top 50 → top 10; excludes already shown books |
| **Guard** | Regex rules written on these same 100 requests (so tuned to them) | CDN/WAF + rate limits per session/IP + input cap + a small-LLM classifier, tested on a held-out red-team set |
| **Escalation** | Only counted and priced | Re-ask once, then the flagship model via the gateway; logged with the reason |
| **"No match"** | Reason read from the text (out-of-stock books named with a warning); alternatives from keyword search, shown even if irrelevant (r015: mushrooms → an Alps guide) | Reason codes in JSON (`out_of_stock`, `not_sold`, `over_budget`) checked against the index; alternatives only above a relevance threshold; "notify me" for out-of-stock books |
| **Session** | Only the rate-limit timestamps | Redis: books already shown, preferences, expiry |
| **Interface** | Text report, `--show` trace in the terminal | Streamed status, then product cards in the shop's web page |
| **Operation** | One batch run, one process | A stateless API in the customer's cloud (AWS Fargate or Scaleway VMs), LiteLLM gateway, retries and fallback, spend limits, EU region |
| **Cost** | Estimated from list prices and median sizes | Billed per call, traced per request (Langfuse), dashboards, alerts |
| **Quality control** | The report tables | The same checks as a CI gate on every prompt, model or index change; LLM judge on 2% of traffic; click tracking per book id |

## 6. Limits

- **Tuned on its own test data.** The guard rules and the budget and gift rules were written while looking at these 100 requests, so the 0 false positives are optimistic.
- **Free text → ids is an approximation.** The parser counts a book "only mentioned with a stock warning" as a mention, not a recommendation; one Claude heading is mis-read as a title (r087). Production avoids this with JSON output.
- **The recorded answers were written from the shop's search results, not from our candidates.** So "accepted books among our top 10" (57–65%) measures how much our keyword search overlaps with the shop's search, not a validator rule.
- **The cost is an estimate:** list prices, the median answer length, no judge sampling and no fixed costs.

## 7. How it would grow into the real thing

1. Replace the stand-in for **understanding** with a Mistral Small 4 call (JSON schema). Measure search recall against Claude's queries: to_verify V8.
2. Replace the stand-in for **answering** with Large 4 and Small 4 on the same candidates, and compare them with the eval set: V3, V7.
3. Replace BM25 with the **OpenSearch** hybrid index on a representative catalogue sample: V5a, V12.
4. Turn the report tables into **CI gates** (§6 of the design).
5. Wrap the steps in an API service. The step functions (`guard`, `understand`, `search_and_rank`, `validate`, `cards`) are already separate, so each one can be swapped for its production version.
