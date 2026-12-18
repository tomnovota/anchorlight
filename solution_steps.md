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
| 6 | Design the target solution, compare it with the baselines, recommendation + rollout + how we'd know | 1.5 h | ~1.5 h |
| 6b | Offline prototype of the pipeline (+ "no match" policy) | *only if time* | ~1.5 h |
| 6c | AWS deployment variant | – | ~0.5 h |
| 7 | Presentation (Czech) + submission package | 2 h | |
| | **Total** | **~12 h** | **~12 h so far** |


## 1. Overall scan of the repo and the problem
- Read the assignment, the model cards, the data files and the job description (Anchorlight AI = AI cost assurance; the bookshop is a simulated customer).
- Mapped the data: Claude run 1 (real traffic) and run 2 (re-sent requests), the Vega full runs, and the single-turn replays for 4 models.
- First numbers:
  - Vega saved only 23%, not 50%: 7.3 calls per request vs Claude's 3.9.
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
  - The search understands only English keywords: 55 of 76 Czech queries return nothing (first counted as 55 of 68; corrected in step 7).
  - The assistant is stateless, though customers send several messages per session.
  - Plain-text output with no links or ids.
  - Scraper and injection traffic.
  - A median latency of 10 s.
- Key insight: Vega saves on English requests but nothing on Czech ones (first scan: −54% vs 0%, with the scraper counted as English; on customer requests only −39% vs +3%, step 5). The model is compensating for weak tools, so "what work is the shop paying for?" comes before "which model?".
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
- **New trap: client timeout + retry.** A call that takes over 30 s is re-sent with the same turn number, and the first attempt is still billed: 28 calls in run 1 = **7.5% of Claude's bill**. It explains the latency tail: **Claude p90 40.4 s → 12.2 s without the failed attempts** (p50 10.1 → 9.5 s, customer requests). Replay turn numbers are logical turns (retries removed).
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

## 6. Design of the target solution
- **Steer from the user:** design only, no build; a realistic catalogue (~500k titles, so "whole catalogue in the prompt" is out); any model, **EU preferred** (Anchorlight's goals: EU AI independence and a **price guarantee**); the cost of each part; several directions.
- One pipeline: guard → understanding (small EU LLM) → hybrid multilingual search → rerank → **one answer call with JSON book ids** → validator → product cards. Hard caps give a known worst case per request.
- `src/design_cost.py` → `results/design_cost_report.md`: cost per component, per direction, 3 volumes, incremental break-even, self-hosting, latency budget.
  - **Measured from the data:** token sizes (a candidate book ≈ 243 tokens) and latencies.
  - **Real-world prices checked by the user:** Mistral (Large 4, Small 4, Ministral 3 3B, Embed, +10% EU), Scaleway Paris infrastructure, EU GPUs.
  - **Still assumptions:** see [to_verify.md](to_verify.md).
- **B's answer model became Mistral Large 4**, priced uncached: the cache saving counts only once the EU endpoint shows hits. Small 4 is the cheaper comparison.

  | direction | $/request | worst case | fixed/month | p50 | note |
  |---|---|---|---|---|---|
  | A lean (Small 4, no understanding step) | $0.0011 (−97%) | $0.002 | €403 | 1.2 s | weak on nuance; Czech quality unproven |
  | **B balanced (Large 4 + 5% escalation)** | **$0.0043 (−88%)**; cache hit −91%; Small 4 −95% | $0.043 | €485 (AWS ~$723, rough) | 2.2 s | recommended |
  | C premium (Claude answers, 10% judged, HA) | $0.0134 (−63%) | $0.047 | €679 | 4.9 s | slowest; not EU-independent |

- **Volume decides.** Incremental break-even: B beats today's Claude above ~17k requests/month, but **Claude + phase 1 fixes only above ~40k** (~56k on AWS, rough prices). Below that, B is justified by latency, the Czech search, measurable clicks and EU independence, not by cost. The shop's volume is the first question to ask. Self-hosting pays off only from ~157k (one L4, small model) to ~573k (one H100) requests/month.
- Personalisation: in-request and in-session only (already read, already shown, gift detection); an opt-in profile is later (no identity in the data).
- Rollout kept as three phases with gates (fixes on Claude → pipeline on Claude → EU model), so each quality change has one cause.
- Consistency pass over all files: turns are "3.9 billed calls (3.6 turns without retries)"; latency is quoted for customer requests (p50 10.1 s, p90 40.4 s); the 100-book catalogue is ~39k tokens (an early estimate said 18k); both now come from code (`cost_report.md`, `design_cost_report.md`).
- Output: [design.md](design.md), [to_verify.md](to_verify.md)
- Time: estimate 1.5 h · actual ~1.5 h

## 6b. Offline prototype of the pipeline
- `src/prototype.py` → `results/prototype_report.md`, `results/prototype_runs.jsonl`; explained in [prototype.md](prototype.md). It runs the 100 real requests through direction B:
  - **real:** guard, search, validator, product cards;
  - **recorded model outputs from the traces:** the two LLM steps (understanding, answer).
- `--show <request> --answers <model>` traces one request step by step (for a live demo).
- **Results:**
  - The guard rules stop all 8 abuse requests and no customer; the 3 pastes are capped.
  - The validator rejects gpt-pluto's 18 out-of-stock books, Vega's translated titles and the r064 reading-log titles.
  - Mean cost estimate $0.0039/request; the pastes go from $0.30–$0.42 to $0.006.
- **New finding:** a validator can't catch a wrong "we have nothing", and a search score can't separate correct from wrong no-matches (3.1–4.9 vs 0.0–11.0).
- **Closing the gap** ([design.md](design.md) §3a):
  - **The policy:**
    - a "no match" must give a checkable reason (the books it cites really are out of stock);
    - unverified ones get a second opinion;
    - every no-match shows the 3 closest books from a relaxed search.
  - **Result:** only 1 of 26 wrong "nothing" answers gets past all three (in Vega's old loop).
  - **Escalations:** Claude 2%, Vega replay 9% (mostly translated titles), so B's budget is 5%.
- Limits: the rules were written on the same 100 requests; the answers were written from the shop's search, not from our candidates; the search is keyword-only.
- Time: ~1 h

## 6c. AWS
- The job ad asks for "cloud (ideally AWS)" as a candidate skill, and Anchorlight deploys into the customer's environment. So the deployment got an **AWS Frankfurt** reference stack (Fargate, OpenSearch Service, ElastiCache, Bedrock or the Mistral API, WAF), next to Scaleway.
- **The design doesn't change; the hosting does:**
  - AWS fixed cost is ~$723/month for B, about 1.4× Scaleway. These are my rough prices, not checked: to_verify V26–V28.
  - So B needs ~56k requests/month (vs ~40k) to beat Claude + phase 1 fixes.
  - EU independence becomes partial: EU models, but a US infrastructure provider.
- `src/design_cost.py` now prices both clouds.
- Time: ~0.5 h (with 6b's no-match follow-up)

## 7. Review, presentation and submission package
- **Review against the raw data:** `run_all.sh` reproduces `results/` byte for byte; costs, retries (7.5%), zero caching, the r061 leak and the Czech "no book" mechanism re-checked from the raw traces.
- **design.md §1 rewritten** as measured / simulated / modelled. The Czech claim corrected: given Claude's search results, Vega is +15 pp "no book" [+3, +27] in Czech, outside the noise floor; all 5 cases are Claude's own picks with translated titles (checked). The replays cover 69/89 requests.
- **Deck:** `presentation/deck_long.html` (then `deck.html`; 28 slides, English, spoken in Czech). Figures come from `src/figures.py` (matplotlib, `requirements.txt`, `.venv` via uv). `presentation/export_pdf.sh` regenerates the figures and writes the PDF (Playwright Chromium).
- `src/bootstrap.py` refactored into `quality_diffs()` / `cost_diffs()` for reuse; its report is unchanged.

- **Audit of every number in the documents** (at the user's request, after the 55/68 discrepancy). Script: extract the numbers, set aside those that appear in generated reports, recompute the rest from the raw traces. Result:
  - most early facts reproduce (135/480 empty searches, 660-token prefix, 90 sessions, 16 gift requests, 35/30/24 Vega "no book" counts, 87/100 shared books, retries 28 = 7.5%, replay errors);
  - corrected: "55 of 68" → **55 of 76** Czech queries; 318 → **285** `book_detail` calls (318 included the calls inside timed-out attempts); Vega "−54% on English" → **−39%** on customer requests (the first scan counted the scraper as English); cost spread → **$0.003–$0.42**; "17 answers end with an offer" confirmed as **17 offer to search again** (14 customer);
  - these facts are now computed in `src/extra_checks.py` (a new section of `results/extra_report.md`). No conclusion changed.
- **README.md** written for reviewers; `CLAUDE.md` updated (presentation folder, fact sources).

## ▶ Where to continue (next session)
1. The user reviews the decks (`presentation/deck.html` main, 61 slides; `presentation/deck_short.html` 20 slides; `presentation/deck_long.html` long) and README → iterate; re-export with `./presentation/export_pdf.sh`.
2. Commit everything, including `presentation/`, when the user asks.
3. Rehearse: the deck in Czech, the live demo `python3 src/prototype.py --show r036 --answers vega_replay`.
