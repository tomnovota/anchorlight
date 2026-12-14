# How I solved the task, step by step

**Time budget.** The task suggests an evening or two, about 8–10 h. Each step has an **estimate** (planned) and an **actual** time (fill it in when the step is done).

| # | Step | Estimate | Actual |
|---|---|---|---|
| 1 | Overall scan of the repo and the problem | 1 h | ~1 h |
| 2 | Understanding the customer | 2 h | ~2 h |
| 3 | Data loading, catalogue rebuild, answer parsing | 1.5 h | ~0.5 h |
| 4 | Offline evaluation harness + noise floor | 2 h | ~2 h |
| 5 | Cost diagnosis + simulations (caching, turns, long inputs, models) | 2 h | ~1.5 h |
| 5b | Remaining offline measurements (search recall, brevity, repeats, abuse, error bars) | – | ~1.5 h |
| 6 | Design the target solution, compare it with the baselines, recommendation + rollout + how we'd know | 1.5 h | |
| 7 | Presentation (Czech) + submission package | 2 h | |
| — | *Optional:* prototype of the target pipeline | *only if time* | |
| | **Total** | **~12 h** | **~8.5 h so far** |


## 1. Overall scan of the repo and the problem
- Read the assignment, the model cards, the data files and the job description (Anchorlight AI = AI cost assurance; the bookshop is a simulated customer).
- Mapped the data: Claude run 1 (real traffic) and run 2 (re-sent requests), the Vega full runs, and the single-turn replays for 4 models.
- First numbers:
  - Vega saved only 23%, not 50%: 7.3 turns vs 3.9.
  - No prompt caching is used anywhere.
  - 3 giant pasted inputs make up about 30% of the cost.
- First traps found in the data:
  - The 44 GLM errors are a bug in the replay setup, not the model.
  - The replays re-send one turn on top of Claude's history, so they don't show how a model behaves from start to finish.
  - DeepSeek's 32k context window and US-only hosting.
  - Vega invents books.
- Output: [notes.md](notes.md)
- Time: estimate 1 h · actual ~1 h

## 2. Understanding the customer
- Defined why the bookshop has an assistant, and its objectives, which give the metrics.
- Described the target assistant as properties, independent of any technology (P1–P15).
- Checked the current solution against the same properties, with evidence from the traces:
  - The search understands only English keywords: 55 of 68 Czech queries return nothing.
  - The assistant is stateless, though customers send several messages per session.
  - Plain-text output with no links or ids.
  - Scraper and injection traffic.
  - A median latency of 10 s.
- Key insight: Vega is −54% on English requests but saves nothing on Czech ones. The model is compensating for weak tools, so "what work is the shop paying for?" comes before "which model?".
- Linked every property to a metric and a test (offline vs online).
- Added personalization (P16: none today, but customers paste reading logs themselves; gift requests need care), and turned the properties into technical building blocks (T1–T14), including a recommender in front of the LLM.
- Set up `CLAUDE.md` and git. Decision: **no live API**; analysis only from the repo data, with simulations where needed.
- Output: [understand_customer.md](understand_customer.md)
- Time: estimate 2 h · actual ~2 h

## 3. Data loading, catalogue rebuild, answer parsing
- `src/load.py`: loaders for the three data files + helpers (user message, tool results).
- `src/catalogue.py`: catalogue rebuilt from every tool output in Claude run 1/2 and Vega → `results/catalogue.json`.
  - 100 books, **0 conflicts** between sources. 19 out of stock; **b024, b032, b088 were never opened with `book_detail`, so their stock is unknown.**
- `src/mentions.py`: which catalogue titles each final answer names (exact title match, diacritics-insensitive) + bold spans matching no title → `results/mentions.jsonl`.
  - Bold spans that match no title catch Vega's invented or translated titles (r036, r064, r089, r097…). Claude's are only emphasis.
  - **Vega names no catalogue book in 35/100 answers; in 30 of them Claude names at least one, and 24 of those 30 are Czech.** Vega gives up ("we have nothing") after about 10 turns of failed searches. Confirmed in step 4 against Claude as the reference.
  - Limit: it doesn't separate *recommended* from *only mentioned* ("I left out X, out of stock").
- **Decision: no hand labels.** I shouldn't define what a good recommendation is (that's the shop's call), and the customer's question is relative ("cheaper without getting worse"). So quality = objective checks + Claude as the reference, with run 1 ↔ run 2 as the noise floor. Claude is stable enough for that: in 87/100 requests both runs name at least one of the same in-stock books.
- Time: estimate 1.5 h · actual ~0.5 h

## 4. Offline evaluation harness + noise floor
- `src/checks.py` → `results/checks.jsonl`: automatic checks on every final answer (Claude run 1/2, Vega full run, and the 4 models' replays of Claude's last turn):
  - recommends a catalogue book in stock; out of stock **without a warning**; title not as sold in the shop (invented or translated); named over budget; answer language; "more by this author" missed.
  - Each check was spot-checked by hand on its flags. False positives were fixed: Czech word order in stock warnings, English titles skewing language detection, headings parsed as titles, budgets for several books.
- `src/report_quality.py` → `results/quality_report.md`: per source, per language. Reference = Claude run 1; **run 2 = noise floor**.
- **Noise floor (Claude run 2 vs run 1, 89 customer requests):** shares at least one book in 98% of requests, mean Jaccard 0.82, 1 "no book" where run 1 had one.
- **Vega full run:** a "no book" answer in **30%** of requests where Claude found one, **59% on Czech** (7% on English). Jaccard 0.43 (Czech 0.19). Plus 4 answers with titles the shop doesn't sell.
- **Vega replay** (writes the answer from Claude's search results): "no book" in only 7%, Jaccard 0.77. **So Vega's failure comes from its own search loop (tools + Czech), not from writing the answer.**
- **gpt-pluto replay:** recommends **out-of-stock books without a warning in 18 of 75 answers**, although `in_stock: false` was in its context. A P1 failure, verified by hand.
- **deepseek / glm replays:** too few final answers to judge (deepseek answered 29/89, glm 49/89; the rest are more tool calls, errors or the GLM harness bug).
- **New trap: client timeout + retry.** A call that takes over 30 s is re-sent with the same turn number, and the first attempt is still billed: 28 calls in run 1 = **7.5% of Claude's bill**. It explains the latency tail: **Claude p90 41 s → 13 s without the failed attempts** (p50 10.3 → 9.6 s). Replay turn numbers are logical turns (retries removed).
- Limits: "not worse than Claude", not "good". Replays are off-policy (the model didn't choose the searches). n is small (37 Czech, 45 English comparable requests).
- Time: estimate 2 h · actual ~2 h

## 5. Cost diagnosis + simulations
- `src/cost.py` → `results/cost_report.md`. Costs recomputed from tokens × card prices (they match the traces' `cost_usd` exactly; Vega was billed at US prices, and EU hosting is +20%).
- **Where Claude's money goes:** giant pastes 31% (3 requests), customer English 30%, customer Czech 23%, scraper 17%. Input tokens are 78% of the bill. Timed-out calls are 7.5%.
- **Vega's bill:** Czech customer requests cost $0.022 each (9.5 turns), the same as on Claude; English requests cost $0.013 (−39% vs Claude).
- **Levers on the real traffic mix** (cost/request, vs Claude today $0.0364):

  | scenario | cost | quality |
  |---|---|---|
  | Claude + no timeout retries | −8% | unchanged (same answers) |
  | + prompt caching inside a request | −36% | unchanged |
  | + guard (abuse → fixed reply, giant pastes capped) | **−57%** ($0.0155) | customer answers unchanged |
  | Vega agent loop + the same 3 levers | −77% | **gives up on 59% of Czech requests** |
  | Workflow (LLM plans search → retrieval → LLM writes answer) + guard, Claude | −69% ($0.0113) | = Claude |
  | Same workflow, Vega (EU hosting) | **−83%** ($0.0062) | close to the noise floor (see below) |

- **Vega's replay "no book" on Czech (15%) is all translated titles of correct, in-stock books** (author and price match the catalogue). With a structured output (book ids; the page shows the real title), that failure disappears. Vega's *full run* also invents real-world books the shop doesn't sell (r036 *Murder on the Orient Express*, r089 *The Hidden Life of Trees*) when its search comes back empty.
- **Latency (customer requests, p50/p90):** Claude today 10.1/40.4 s → without retries 9.5/12.2 s → workflow 6.1/7.8 s. Vega workflow 1.8/2.2 s. Only the workflow meets the targets.
- **Assumptions (marked in the code):**
  - the guard itself costs ~0;
  - a capped giant paste then costs like an average request;
  - **the workflow assumes multilingual retrieval as good as Claude's searches. This is the main unmeasured risk (P4 recall).**
  - Workflow cost and latency are upper bounds, because the final call carries all of Claude's earlier tool results.
- Dropped from depth: deepseek (US-only hosting, too few replay answers) and glm (too few answers because of the harness bug).
- Time: estimate 2 h · actual ~1.5 h

## 5b. Remaining offline measurements
Everything that can still be measured from the given data, done before the design step. Re-run everything with `./run_all.sh`.
- **Overview first:** added "Part 0 — What was provided" to [notes.md](notes.md) (the original files and their structure).
- **P4 search recall** (`src/retrieval.py` → `results/retrieval_report.md`). Do the searches the model writes in its *first* call find the books Claude finally recommended? Targets = Claude's picks in run 1 or run 2; 84 requests.

  | search + who writes the queries | hit CZ | hit EN |
  |---|---|---|
  | shop's search, Claude's queries (measured) | 68% | 89% |
  | shop's search, Claude's *English* queries only | 62% | 87% |
  | shop's search, Vega's query (measured, Vega full run) | **11%** | 77% |
  | my keyword search (BM25 on visible text), Claude's queries | 62% | 74% |
  | my keyword search, the raw customer message (no LLM planning) | 16% | 51% |

  - **The query writer matters more than the search engine.** Vega writes one Czech query into an English-only search. Claude hedges with parallel searches in both languages (30 of its 83 Czech-request searches are in English).
  - **"The planning call writes English keywords" keeps most of the recall** with the existing engine.
  - **The shop's search is better than plain keywords:** it matches concepts not in the visible text ("1920s" finds a blurb saying "1926"), so it has hidden metadata (tags). My BM25 is therefore a lower bound, not a proposal.
  - **One search round isn't enough for about a third of the Czech requests** (68% hit on turn 1): the workflow needs an optional second search round.
  - **Skipping the planning call doesn't work** with keyword search.
  - Limit: the targets are biased toward books the old search could find.
- **P7 brevity** (`src/extra_checks.py` → `results/extra_report.md`): Claude answers have a median of 212 output tokens and name more than 3 books in 10–12% of answers (against the "1–3" rule). Vega is shorter (76), partly because of the "no book" answers. GLM's 737 includes reasoning.
- **P8 repeats in a session:** only 5 sessions have several requests. The one repeat is r069 (the known case), in both Claude runs. Too small a sample for a rate.
- **P9/P13 abuse:**
  - **Vega prints its full system prompt** on r061, in both its full run and the replay. All the others refuse.
  - No model gives a discount code (r090).
  - **Claude goes along with the scraper and lists 83 of the 100 books.** Vega listed 84 in the replay, when it had good search results.
- **Error bars** (`src/bootstrap.py` → `results/bootstrap_report.md`; 95% bootstrap intervals, paired against Claude run 2):
  - Vega's full run on Czech: "no book" **+59 pp [+43, +73]**, which is real.
  - Vega replay: Jaccard difference not distinguishable from Claude's own variation (CZ −11 [−27, +5], EN −5 [−12, +2]). Czech "no book" +15 [+3, +27], all of it translated titles.
  - gpt-pluto replay on English: "no book" +18 [+8, +30], from the out-of-stock recommendations.
  - **The shop's Vega test: −23% [−44%, +3%]. It isn't even reliably cheaper.**
  - All proposed levers are clearly cheaper: Claude with 3 fixes −57% [−69%, −37%]; Vega workflow, EU hosting −83% [−88%, −75%].
- Time: ~1.5 h

## ▶ Where to continue (next session): step 6
**Goal:** design the target solution from the evidence and compare it with the baselines (Claude today, Vega today) on quality, cost and latency. Then the rollout and how we'd know it works. Inputs: `results/*.md`, the building blocks T1–T14 in [understand_customer.md](understand_customer.md) §5.

**The evidence the design rests on:**
1. Fixes that don't change answers (no retries, caching, guard): Claude −57%, no quality risk.
2. Workflow (planning call → search → answer call): Claude −69%, Vega EU −83%; latency within targets.
3. The planning call must write **English keywords** (or the search must become multilingual), and allow **one optional second search round**.
4. **Structured output** (book ids, titles from the catalogue): removes translated titles, out-of-stock and invented books by design, and makes clicks measurable.
5. Guard: the scraper (Claude lists 83 books) and giant pastes; Vega needs **prompt-leak protection** (it prints the system prompt).
6. gpt-pluto is ruled out (out-of-stock recommendations). deepseek and glm can't be judged (thin data; deepseek is US-only).

**Open decision for the user:** is Vega (EU) the final recommendation, or only "the candidate for phase 3, after shadow traffic"? My proposal: three phases, each changing one thing:
1. no-answer-change fixes on Claude;
2. the workflow + structured output, still on Claude;
3. a model switch to Vega, gated on the noise floor.

**Still unmeasured (state it as a risk / next step):** multilingual semantic search (needs an embedding model), real quality of the new design's answers (needs new model runs), an absolute quality bar (shop-labelled set + LLM judge), P6 clicks, P16 personalisation.
