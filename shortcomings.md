# Known shortcomings

Evidence ids refer to `data/traces_A.jsonl` run 1 unless stated otherwise. Numbers come from `results/` (`./run_all.sh`).

## 1. The existing solution (the shop's assistant on claude-sol-5)

| # | Area | Shortcoming | Evidence | Impact |
|---|---|---|---|---|
| S1 | Search | Doesn't work for Czech queries | 55/76 Czech queries return nothing (customer requests); Vega's Czech queries find a right book in 11% of requests (Claude's in 68%) | Wasted turns; Vega's "we have nothing" on 59% of Czech requests |
| S2 | Search | No stock in results → one extra `book_detail` call per candidate | 285 `book_detail` calls in 100 requests (318 incl. timed-out attempts) | More turns, cost, latency |
| S3 | Search | Author search fails; top 5 only, no pagination | r070 (Claude) and r041 (Vega): "nothing else by this author", which is wrong | False "we don't have it" |
| S4 | Design | Open agent loop: the whole history is re-sent on every turn | 3.9 billed calls per request (3.6 turns without retries), ~10.9k input tokens; input = 78% of the bill | Cost grows faster than the number of turns |
| S5 | Cost | No prompt caching; the fixed prefix (~660 tokens) is below the 1,024-token cacheable minimum | 0 cached tokens anywhere; caching would save 36% | Overpaying for repeated input |
| S6 | Client | 30 s timeout + retry; the abandoned call is still billed | 28 calls = 7.5% of the bill; p90 latency 40 s → 12 s without them | Cost and the latency tail |
| S7 | Guard | No input-size cap | 3 pasted reading logs (r038, r064, r083) = 31% of the bill | Unpredictable cost ($0.003–$0.42 per request) |
| S8 | Guard | No abuse protection (rate limit, bot detection, bulk requests) | Scraper session s_e2feb055badf: 17% of the bill, 83/100 books listed | Paying flagship prices for a competitor's scraping |
| S9 | Security | Prompt-leak protection depends on the model only | Vega prints the full system prompt (r061); Claude refuses | Any model switch is a security risk without a guard |
| S10 | Conversation | Stateless: every request is `[system, user]` | r069 repeats r051's books in the same session; 17/100 answers offer to search again (14 customer), a follow-up the assistant can't continue | Poor experience; repeated recommendations |
| S11 | Output | Free text: no book ids, links or product cards | Translated titles the customer can't find (r073; Vega in the replays) | Recommendations can't become clicks; outcomes can't be measured |
| S12 | Prompt | Missing rules: abuse, huge inputs, verbatim titles, "already read", number of books | Claude names more than 3 books in 10–12% of answers; Claude invents a budget (r007: `max_price` 350, none stated) | Inconsistent answers |
| S13 | Latency | Far from the targets (p50 ≤ 5 s, p90 ≤ 10 s) | Customer requests: p50 10.1 s, p90 40.4 s | Customers leave |
| S14 | Operations | No quality evaluation, no feedback signal, no regression suite | Nothing in the traces besides cost, tokens and latency | Changes (e.g. the Vega test) are judged on price only |
| S15 | Process | The model switch was tested without a quality check and without looking at the workload | Vega: −23% [−44%, +3%], not reliably cheaper, and worse on Czech | A wrong conclusion ("the cheaper model doesn't help") |
| S16 | Personalisation | No customer identity, history or profile | Customers paste their reading logs themselves (r038, r064, r083) | Missed relevance; giant inputs |

## 2. The provided data

### 2a. Mistakes and traps (it looks like one thing, but it is another)

| # | Issue | Evidence | How it's handled |
|---|---|---|---|
| D1 | Retried calls look like extra turns: the same `turn` number appears twice, and `totals.turns` counts both | r004: turn 2 twice (30.0 s, then 4.3 s) | `logical_turns()`; retries reported as a cost and latency finding |
| D2 | GLM replay errors are a bug in the replay setup, not the model | 44 × "reasoning must be passed back" | Not counted as GLM failures; GLM not judged |
| D3 | Replays are single calls on top of Claude's history (off-policy), with no tool results | They show how a model *continues* Claude's conversation, not how it runs one end to end | Only the final-answer call is compared; stated as a limit |
| D4 | At Claude's final turn, many replayed models call more tools instead of answering | Answers: gpt-pluto 80, Vega 78, GLM 52, DeepSeek 32 of 100 | Quality only on the answered requests; a possible selection bias |
| D5 | DeepSeek's 32k context fails on the giant pastes | 10 × `context_length_exceeded` | Infrastructure limit, not quality |
| D6 | Transient 429/5xx errors in the replays | 36 rate-limit or server errors across 4 models | Treated as infrastructure |
| D7 | Vega was billed at US prices; EU hosting is 20% dearer | Traces match the US price exactly | EU price shown separately (GDPR) |
| D8 | Run 2 and Vega are batch re-runs on later days (14 and 20 Oct), not real traffic | `received_at` | Fine for answers; latency and rate limits may differ from production |
| D9 | Stock unknown for 3 books | b024, b032, b088 never opened with `book_detail` | Excluded from the stock checks |
| D10 | The search uses hidden metadata that the tool results don't expose | "1920s" finds a blurb saying "1926" (r001) | A rebuilt search is only a lower bound |

### 2b. What is missing for a proper analysis

| # | Missing | Consequence | What we did instead / next step |
|---|---|---|---|
| M1 | Ground-truth labels (which books are correct for a request) | Only "not worse than Claude", not "good" | Claude run 1 as the reference, run 2 as the noise floor; next: a set labelled by the shop + an LLM judge |
| M2 | Outcome data (clicks, purchases, ratings) | No link between quality and revenue | Next: structured output + click tracking, then an A/B test |
| M3 | Full end-to-end runs for gpt-pluto, DeepSeek and GLM | No end-to-end cost or quality for them | Replays as a stand-in; full runs in shadow traffic |
| M4 | Catalogue file, search code or configuration | Search can't be reproduced or improved faithfully | Catalogue rebuilt from tool results |
| M5 | Business numbers: monthly volume, real bill, margin, budget | No absolute savings or ROI | Cost per request; current cost as the aim |
| M6 | Sample size and sampling method | 89 customer requests (37 Czech / 45 English comparable); wide intervals; unknown whether it's representative | Bootstrap error bars; ask the shop how the sample was drawn |
| M7 | Conversation history and customer identity | P8 (multi-turn) and P16 (personalisation) can't be measured; only 5 sessions with several requests | Stated as unmeasured |
| M8 | Time to first token / streaming; frontend capabilities | TTFT target (≤ 1.5 s) can't be checked; unknown whether product cards are possible | Questions for the shop |
| M9 | Independent model facts | Model cards give the maker's benchmarks only; Czech support "not stated" for Vega and DeepSeek | Judged on the traces, not on the benchmarks |
| M10 | Permission for new model calls | The new design's real answers are not measured | Simulation from the existing calls; validation as a rollout step |
