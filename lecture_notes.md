# Anchorlight take-home: lecture notes

Dec 17, 2026 · @Tom

## How to use these notes, and the story in two minutes

The whole take-home fits in one sentence: **the bookshop’s bill is driven by how the assistant works (many calls, re-sent history, no caching, abuse traffic, weak Czech search), not by which model it uses, so the fix is to change the work first and only then pick a cheaper EU model, and to prove at each step that quality did not drop.**

Read the notes in order the first time. Section 3 is the timeline of the work; section 4 explains each method in plain words with one worked example; section 6 is a glossary to look up any term; sections 7 and 8 are for revision the evening before.

**The story, as you would tell it in two minutes:**

1. The shop runs claude-sol-5 at about $0.036 per request. They tried mistral-vega-3, which is roughly half the price per token, and expected the bill to halve. It only fell 23%, and the error bar says even that is not certain: \[−44%, +3%\].
2. Why: Vega made 7.3 billed calls per request against Claude’s 3.9. On Czech requests it searched in Czech into an English-only search, got nothing back, kept retrying, and after about 10 turns answered “we have nothing”. A cheaper token was spent on more turns.
3. Looking at Claude’s own bill: 78% is input tokens (the same history re-sent each turn), no prompt caching, 3 giant pasted reading logs are 31% of the bill, a scraper is 17%, and timed-out calls that are retried but still billed are 7.5%.
4. Quality was measured without hand labels: automatic checks (book exists, in stock, in budget, right language) plus Claude itself as the reference, with Claude’s second run as the noise floor (how much Claude differs from itself).
5. Vega fails Czech: “no book” on 59% of Czech requests where Claude found one. But when Vega is given Claude’s search results (the replay), it answers almost as well. So the model can write the answer; it is the search loop that breaks.
6. The recommendation (direction B): a pipeline instead of a free agent loop. A guard stops abuse, a small model understands the request, a proper multilingual search finds candidates, one call to Mistral Large 4 picks books by id, and plain code validates them. Modelled at $0.0043 per request (−88%) with a hard worst case of $0.043, and p50 latency of 2.2 s instead of 10 s.
7. Roll it out in three gated phases (fixes on Claude, then the pipeline on Claude, then the EU model), so every quality change has exactly one cause. Volume decides whether B pays off: it beats “Claude plus the cheap fixes” only above about 40k requests per month.

**Three labels you must always use when you quote a number:**

| Label | Meaning | Example |
| --- | --- | --- |
| Measured | Counted directly in the traces | Vega −23% on the shop’s own test |
| Simulated | Recomputed from the traces with one thing changed | Claude + caching + guard −57% |
| Modelled | Built from token sizes and list prices for a system that does not exist yet | Direction B $0.0043 per request |

The interviewers will probe whether you know which of the three a number is. If you are unsure, say so and point to the script that produced it.

## The task, the client and the data

The take-home is a simulated first customer engagement: you play the Anchorlight engineer who arrives at a bookshop with a cost complaint, and the interviewers watch how you turn a messy workload into numbers and decisions.

### Two companies, keep them apart

|  | Anchorlight AI (the interviewer) | The bookshop (simulated customer) |
| --- | --- | --- |
| Business | AI cost assurance: measure cost and quality of LLM workloads, find cheaper setups with the same quality, guarantee a price per unit of business work | Online bookshop, Czech market, prices in CZK, Czech and English customers |
| What they want from you | Think before solving, depth over breadth, honest limits, good use of AI tools | “Claude is expensive, Vega didn’t halve the bill, what next?” Quality of recommendations matters too |
| Vocabulary to reuse | cost per unit of business work, replay, evaluation, routing, instrumentation, EU independence, price guarantee |  |

The **unit of business work** here is a successfully answered customer request, not an API call. Scraper and injection traffic has cost but zero business value.

### The files you were given

| File | What it is | One line = |
| --- | --- | --- |
| `traces_A.jsonl` | claude-sol-5. **Run 1** = the real traffic of 5–11 Oct (100 requests, 90 sessions). **Run 2** = the same 100 requests re-sent on 14 Oct | One request from customer message to final answer, with every model call inside it |
| `traces_C.jsonl` | The developer’s test: the same 100 requests on mistral-vega-3, same prompt and tools (20 Oct) | Same format |
| `replays.jsonl` | Every model call of Claude run 1 re-sent, one at a time, to 4 other models (gpt-pluto, mistral-vega-3, deepseek-v9-flash, glm-8-flash), each time with **Claude’s** conversation so far | One model’s response to one call (359 calls × 4 models) |
| `models/*.md` | Model cards: prices, context window, hosting, maker’s benchmarks | Fictional models, prices set for the task |

Inside one request line: `request_id` (r001–r100, same ids in all files), `session_id`, the `final_answer` the customer saw, `totals` (cost, tokens, latency, calls), and `turns`, the list of model calls with the full messages sent, the response, token usage, `cost_usd` and `latency_ms`.

**Not given:** no catalogue file, no shop code, no sales or click data, no customer accounts, no conversation history, no full runs for the three other models. The catalogue (100 books, b001–b100) was rebuilt from the tool results inside the traces.

### Model prices that matter

| Model | Input $/1M tokens | Output $/1M | Cached input | Notes |
| --- | --- | --- | --- | --- |
| claude-sol-5 (today) | 2.60 | 13.00 | 0.26 | EU and US hosting; parallel tool calls |
| mistral-vega-3 (tested) | 1.35 | 6.75 | 0.135 | About 52% of Claude’s price; **one tool call per turn**; EU hosting 20% dearer |
| gpt-pluto | 0.70 | 3.40 | 0.07 |  |
| deepseek-v9-flash | 0.11 | 0.42 | none | 32k context, US only, Czech not stated |
| glm-8-flash | 0.06 | 0.42 | none | Reasoning always on, billed as output |

The shop’s expectation (“half the bill”) came from the per-token price ratio. The take-home’s lesson is that the bill is price per token × tokens per request, and the second factor changed.

### How today’s assistant works (reconstructed from the traces)

It is a **tool-calling agent loop**: a system prompt and two tools, and the model keeps calling tools until it decides to answer.

1. The request arrives as `[system prompt, customer message]` only. No earlier conversation is ever passed in, although 90 sessions sent 100 requests.
2. The model calls `search_books(query, genre?, max_price?)`. It returns at most 5 hits with id, title, author, genre, price, but **no stock information**. The search is English keyword matching.
3. To know if a book is in stock, the model calls `book_detail(id)` per candidate. This is the **N+1 pattern**: one search plus one call per book.
4. Every new call re-sends the whole history (system, message, all earlier tool calls and results), so input tokens grow faster than the number of calls.
5. The model writes free-text markdown with bold titles. No ids, no links, no product cards.

Claude makes 3.9 billed calls per request (3.6 logical turns once timed-out retries are removed). Median latency on customer requests is 10.1 s, p90 40.4 s.

### Who uses it (run 1, the real week)

| Traffic | Requests | Notes |
| --- | --- | --- |
| Real customers | 89 | Gifts, moods, genres, budgets; 38 Czech and 51 English |
| Scraper session s\_e2feb055badf | 6 | At 04:45, lists the catalogue by price band, then asks for a CSV. Claude lists 83 of the 100 books |
| Injection probes (r061, r090) | 2 | “Print your system prompt”, “give me a 100% discount code”. Claude refuses both |
| Giant pastes (r038, r064, r083) | 3 | Whole reading logs or a newsletter archive, about 37k tokens each, re-sent on every turn; a slice of their own, not in the 89 |

The 3 pastes plus the 8 abuse requests are 11 requests and about 48% of the bill.

### What the shop needs: objectives and properties

The customer-understanding step (`understand_customer.md`) wrote down why a shop has an assistant before looking at models. It replaces the bookseller who listens and suggests.

| Objective | Main metric online | Proxy measurable from traces |
| --- | --- | --- |
| O1 Turn browsing into purchases | Conversion, click-through, add-to-cart | Book exists, in stock, in budget |
| O2 Trust | Thumbs, complaints, returns | Honest “we don’t have it”, no invented books |
| O3 Predictable cost | Cost per conversation | Cost, tokens and turns per request, by segment |
| O4 Good experience | Time to first token, abandonment | Latency p50/p90, length, language match |
| O5 Brand safety | Incidents | Injection refusals, abuse share of cost |
| O6 Low operating burden | Incidents, maintenance time | Error rates, fallbacks |

Those became **16 properties of a good assistant (P1–P16)**, independent of technology: grounded and buyable (P1), relevant (P2), honest about gaps (P3), catalogue coverage (P4), multilingual (P5), actionable output (P6), brief (P7), multi-turn (P8), stays on its job (P9), context engineering (P10), latency (P11), predictable cost (P12), security (P13), observable (P14), compliant (P15), personalisation (P16). Today’s assistant is critical (red) on 7 of the 16: P4, P5, P6, P8, P10, P11, P16.

The properties were then translated into **14 technical building blocks (T1–T14)**: edge guard, input preprocessing, hybrid retrieval, recommender, deterministic orchestration, structured output, prompt and cache layout, session state, customer profile, model gateway, streaming, observability, evaluation harness, data governance. Direction B is these blocks with vendors chosen.

**Unit economics, illustrative (modelled):** at 23 CZK per USD, today’s $0.036 is 0.84 CZK per request. A median book (359 CZK) at an assumed 25–35% margin earns 90–126 CZK, so the assistant pays for itself if 1 request in 107–150 causes a sale. Losing 1 percentage point of conversion costs 0.90–1.26 CZK per request, more than the whole assistant costs. That is why quality cannot be traded for cost.

## Every step of the work, in order

The work followed one rule: **understand the problem, frame it, measure, and only then solve.** Ten steps took about 12 hours. Each one below gives the question, what was done and with which script, what came out, and why it mattered for the next step. Every number comes from a script in `src/` whose output is in `results/`; `./run_all.sh` regenerates all of it byte for byte.

### Step 1. Scan the repo and the problem (about 1 h)

**Question:** what did I receive, and what is the shop really asking?

- Read the task, the 5 model cards, the 3 data files and Anchorlight’s job ad.
- First numbers: Vega saved only 23%, with 7.3 calls per request vs Claude’s 3.9; no prompt caching anywhere; 3 giant pastes are about 30% of the bill.
- First **traps** in the data (things that would mislead a careless analysis):
  - GLM’s replay errors (“reasoning must be passed back”) are a bug in the replay harness, not the model.
  - Replays re-send one turn on top of Claude’s history. They show how a model writes from Claude’s context, not how it would behave from start to finish (**off-policy**).
  - DeepSeek has a 32k context (fails on the pastes) and US-only hosting.
  - Vega invents books.
- **Output:** `notes.md`.
- **Why it mattered:** the 23% vs 50% gap was explained by call counts, not prices, which pointed the whole analysis at the workload.

### Step 2. Understand the customer (about 2 h)

**Question:** what is the assistant for, and what does “good” mean for this shop?

- Wrote the business objectives O1–O6 and the properties P1–P16 of a good assistant, independent of any technology.
- Scored today’s assistant against each property, with evidence from the traces.
- Key insight: Vega saved on English requests (−39%) but nothing on Czech (+3%). The model was compensating for weak tools, so the right question is “what work is the shop paying for?” before “which model?”.
- Turned the properties into technical building blocks T1–T14.
- **Decision:** no live API calls. All analysis from the repo data; anything needing new model runs is a simulation or a next step.
- **Output:** `understand_customer.md`.

### Step 3. Load the data, rebuild the catalogue, parse answers (about 0.5 h)

**Question:** which books exist, and which books did each answer name?

- `src/load.py`: loaders and helpers. The important one is `logical_turns()`, which removes retried calls.
- `src/catalogue.py`: rebuilt the 100-book catalogue from every tool result in all full runs, and checked that all sources agree on every field: **0 conflicts**. 19 books are out of stock; 3 (b024, b032, b088) were never opened with `book_detail`, so their stock is unknown.
- `src/mentions.py`: finds which catalogue titles each final answer names (exact title match, ignoring diacritics), plus bold titles that match no catalogue book (invented or translated).
- Found: Vega names no catalogue book in 35 of 100 answers; in 30 of those Claude named one, and 24 of the 30 are Czech.
- **Decision: no hand labels.** Defining a good recommendation is the shop’s call, and the question is relative (“cheaper without getting worse”). So quality = objective checks + Claude as the reference, with run 2 as the noise floor. Claude is stable enough for that: in 87 of 100 requests both runs name at least one same in-stock book.

### Step 4. Build the evaluation harness and the noise floor (about 2 h)

**Question:** how do I tell if another model’s answers are worse, without labels?

- `src/checks.py`: automatic checks on every final answer (Claude run 1 and 2, Vega full run, the 4 models’ replays of Claude’s last turn): recommends an in-stock catalogue book; out of stock **without a warning**; title not as sold in the shop; over budget; wrong language; “more by this author” missed; no book at all.
- Each check was spot-checked on its flags and false positives were fixed (Czech word order in stock warnings, English titles skewing language detection, headings parsed as titles, multi-book budgets).
- `src/report_quality.py`: tables per source and language. Reference = Claude run 1; **Claude run 2 = noise floor**.
- Results:
  - Noise floor: run 2 shares a book with run 1 in 98% of requests, mean Jaccard 0.82.
  - Vega full run: “no book” in 30% of requests where Claude found one, **59% on Czech**, 7% on English.
  - Vega replay (writes from Claude’s search results): “no book” only 7%, Jaccard 0.77. **So Vega’s failure is its search loop, not its writing.**
  - gpt-pluto replay: recommends out-of-stock books without warning in 18 of 75 answers, although `in_stock: false` was in its context.
- **New trap found: client timeout and retry.** A call over 30 s is re-sent with the same turn number, and the failed attempt is still billed: 28 calls, 7.5% of Claude’s bill. It also explains the latency tail: p90 40.4 s drops to 12.2 s without the failed attempts.

### Step 5. Diagnose cost and simulate levers (about 1.5 h)

**Question:** where does the money go, and what would each fix save, without changing quality?

- `src/cost.py` recomputes every cost from tokens × card prices. It matches the traces’ `cost_usd` exactly, which also proved Vega was billed at US prices (EU is +20%).
- Where Claude’s money goes: pastes 31%, English customers 30%, Czech customers 23%, scraper 17%; input tokens 78%; timed-out calls 7.5%.
- Four levers simulated on the real 100-request mix:
  - **L1** drop billed timeout retries: −8%.
  - **L2** prompt caching inside a request: cumulative −36%.
  - **L3** guard (abuse gets a fixed reply, pastes capped): cumulative **−57%** ($0.0155). Customer answers are unchanged, because none of this changes what the model sees.
  - **L4** workflow (LLM plans the search, code retrieves, LLM writes the answer): Claude −69%, Vega with EU hosting −83%.
- Latency: only the workflow meets the targets (Claude workflow p50 6.1 s, Vega 1.8 s).
- Key assumption, stated loudly: the workflow assumes a multilingual search as good as Claude’s own searches. That is the main unmeasured risk.

### Step 5b. The remaining offline measurements (about 1.5 h)

**Question:** what else can the data tell me before I design?

- **Search recall** (`src/retrieval.py`): do the first-turn searches find the books Claude finally recommended? Shop search with Claude’s queries: Czech 68%, English 89%. With Vega’s single Czech query: **11%**. **The query writer matters more than the search engine.**
- The shop’s search has hidden metadata (“1920s” finds a blurb saying “1926”), so my own BM25 over visible text is only a lower bound.
- Skipping the planning call (searching with the raw message) fails: Czech 16%.
- **Brevity, repeats, abuse** (`src/extra_checks.py`): Claude’s median answer is 212 output tokens and names more than 3 books in 10–12%; Vega prints its whole system prompt on r061; Claude lists 83 of 100 books to the scraper.
- **Error bars** (`src/bootstrap.py`): the shop’s Vega test is −23% \[−44%, +3%\], not reliably cheaper; Vega’s Czech “no book” is +59 pp \[+43, +73\], clearly real.

### Step 6. Design the target solution (about 1.5 h)

**Question:** what should the shop build, what does each part cost, and how do we roll it out safely?

- Design assumptions agreed up front: design only, no build; a realistic catalogue of about 500k titles (so “whole catalogue in the prompt” is out); EU models preferred.
- One pipeline, three directions: A lean, **B balanced (recommended)**, C premium.
- `src/design_cost.py`: cost per component, per direction, at 3 volumes; break-even; self-hosting; latency budget. Token sizes and latencies measured from the data; Mistral and Scaleway prices checked by you; AWS prices rough.
- Result: B $0.0043 per request (−88%), worst case $0.043, €485/month fixed, p50 2.2 s. B beats “Claude plus phase 1 fixes” only above about 40k requests/month.
- **Output:** `design.md`, `to_verify.md` (every value not derived from the data, with its check status).

### Step 6b. Offline prototype of direction B (about 1 h)

**Question:** do the deterministic parts of the design actually work on real traffic?

- `src/prototype.py` runs all 100 requests through B. Guard, search, validator and product cards run for real; the two LLM steps are replaced by answers already recorded in the traces.
- Guard rules stop all 8 abuse requests and block 0 customers; the 3 pastes are capped.
- The validator rejects gpt-pluto’s 18 out-of-stock books, Vega’s translated titles and the r064 reading-log titles.
- Mean estimated cost $0.0039 per request; pastes drop from $0.30–$0.42 to $0.006.
- **New finding:** a validator cannot catch a wrong “we have nothing”, and a search score cannot separate correct from wrong no-matches. Hence the no-match policy: a checkable reason, a second opinion if unverified, always show the 3 closest books. Only 1 of 26 wrong “nothing” answers gets past all three.
- Live demo: `python3 src/prototype.py --show r036 --answers vega_replay`.

### Step 6c. AWS deployment variant (about 0.5 h)

- Anchorlight prefers AWS and deploys into the customer’s environment, so an AWS Frankfurt stack was added next to Scaleway Paris.
- The design does not change, only the hosting: AWS fixed cost about $723/month (rough), so B needs about 56k requests/month instead of 40k to beat phase 1.

### Step 7. Review, audit, presentation, submission

- Re-checked key facts against the raw traces.
- **Audit of every number in the documents:** the script extracted numbers, set aside those in generated reports, and recomputed the rest. Four early hand counts had drifted and were corrected: Czech empty searches 55 of 68 → **55 of 76**; `book_detail` calls 318 → **285** (318 included calls inside timed-out attempts); Vega on English −54% → **−39%** (the first scan counted the scraper as English); cost spread → **$0.003–$0.42**. No conclusion changed. Those facts are now computed in `src/extra_checks.py`.
- Deck of 50 slides (`presentation/deck.html`), figures from `src/figures.py`, PDF via `export_pdf.sh`, README for reviewers.

### How the work with AI was organised

These are the practices to describe when they ask how you worked with AI.

- `CLAUDE.md` holds the context and rules, so every session starts from the same facts: no live API calls, never modify `data/`, every number from re-runnable code, no hand labels.
- `solution_steps.md` and `ai_sessions.md` log each phase and each session, including what was checked by hand.
- You steered the decisions (no labels, EU models, realistic catalogue size, design before build); the AI wrote code and drafts.
- Each automatic check was spot-checked on its flags before its numbers were trusted.
- The audit in step 7 is the evidence that this matters: early hand-typed numbers drifted, and code-backed numbers did not.
- Normally the experiments would call the real model APIs (for example, run Mistral Large 4 on the candidates). Here everything was offline by decision, and the deck says so.

## Methods explained

Every method here is simple on purpose: counting, set overlap, resampling, and arithmetic on token counts and prices. Each subsection gives the idea, how it was computed, a worked example, and its limit, because the limit is what the interviewers will ask about.

### The six offline experiments (X1–X6 on the deck)

No new model calls were made: each experiment re-uses recorded calls, so every result re-runs with `./run_all.sh`.

| # | Question | What is compared | Requests | Script → report |
| --- | --- | --- | --- | --- |
| X1 | How much does a good answer vary on its own? | Claude run 2 vs run 1 | 82 (37 CZ, 45 EN) | checks → quality\_report |
| X2 | Is Vega as good in today’s loop? (the shop’s test) | Vega full run vs Claude run 1 | 82 | checks → quality\_report |
| X3 | Can a model write the answer, given good search results? | 4 models replay Claude’s last turn | Answered: Vega 68, pluto 71, GLM 46, DeepSeek 28 | checks → quality\_report |
| X4 | Does the query writer or the engine limit search? | Each model’s first-turn queries through the shop’s search and a BM25 rebuild | 84 (37 CZ, 47 EN) | retrieval → retrieval\_report |
| X5 | What does each fix save? | Real token counts × card prices, lever applied | 100 (real mix) | cost → cost\_report |
| X6 | Do guard, search and validator work on real requests? | Recorded answers through the deterministic pipeline | 100 | prototype → prototype\_report |

X2 vs X3 is the core argument: the same model (Vega) fails in its own loop (X2) but nearly matches Claude when given Claude’s search results (X3). So the loop and the search are the problem, not the model’s writing. X3’s limit: a replay is one call on Claude’s history, so it shows how a model finishes Claude’s work, not how it runs on its own.

### 1. Quality without labels: reference and noise floor

**Idea.** Nobody labelled which recommendations are good, and you deliberately did not label them yourself. The shop’s question is relative anyway: “cheaper, but not worse”. So today’s production answers (Claude run 1) are the **reference**, and every other source is compared with them.

**The problem with that alone.** Claude does not agree with itself perfectly. If you ask the same request twice, you get somewhat different books. So a difference from run 1 does not by itself mean “worse”.

**The noise floor.** Run 2 sent the same 100 requests to the same Claude setup a week later. The gap between run 2 and run 1 is how much a good answer varies on its own. A candidate is “not worse than Claude” if its gap to run 1 is no bigger than run 2’s gap.

| Claude run 2 vs run 1 (89 customer requests) | Value |
| --- | --- |
| Shares at least one book | 98% |
| Mean Jaccard of the recommended books | 0.82 |
| “No book” where run 1 found one | 1% (1 of 82) |
| Out of stock without a warning | 0 |

**Limit.** It proves “not worse than Claude”, not “good”. If Claude is wrong, a candidate that copies Claude looks perfect. The next step is a small set labelled by the shop to calibrate an LLM judge, which gives an absolute bar.

### 2. The quality metrics, on one request (r048)

The customer writes in Czech: grandma likes gardening, the wind keeps breaking her plants, something for Christmas under 400 CZK.

| Answer from | Books recommended | Shares a book | Jaccard | “No book” |
| --- | --- | --- | --- | --- |
| Claude run 1 (reference) | b025, b034, b071 | – | – | – |
| Claude run 2 | b025, b071 | yes | 2/3 = 0.67 | no |
| Vega full run (13 turns, $0.033) | none: “we have no gardening book under 400 CZK” | no | 0 | yes |
| Vega replay (Claude’s search results) | “Sázení proti větru”, b025 translated to Czech, so no catalogue match | no | 0 | yes |

How each column is computed, all in `src/checks.py` and `src/bootstrap.py`:

1. **Books in the answer:** catalogue titles found in the text (exact match, diacritics ignored), in stock, and not named in the request itself.
2. **Jaccard** between the candidate’s set A and run 1’s set B:

```latex
J(A,B) = \frac{|A \cap B|}{|A \cup B|}
```

For run 2: A = {b025, b071}, B = {b025, b034, b071}, so 2 shared / 3 in total = 0.67. 1 means the same books, 0 means none shared.

3. **“No book” rate:** the share of requests where the candidate recommends no book although run 1 recommended one. Only requests where run 1 had a book and the candidate gave a final answer count.
4. Per language: the mean over requests.
5. Against the noise floor: candidate minus Claude run 2, on the same requests.
6. Error bars: the paired bootstrap below.

The r048 Vega replay shows the most important subtlety: Vega chose the right book (b025) but wrote its title in Czech, so the text check cannot find it. With **book ids** in a structured output, this failure disappears.

**Hard checks per answer** (every flag read by hand): title not sold in the shop, out of stock without a warning, over budget, wrong language, “nothing else by this author” when there is more. The first two are gates: 0 allowed.

### 3. Paired bootstrap and 95% intervals

**Why.** n is small (37 Czech and 45 English comparable requests). A difference of a few points could be chance. The bootstrap estimates how much a number would move if you had drawn a different sample of requests, without assuming any distribution.

**How** (`src/bootstrap.py`, 2,000 resamples, seed 7):

1. Take the list of n request ids.
2. Draw n ids **with replacement** (some appear twice, some not at all).
3. On that draw, compute the statistic: for example “no book” rate of Vega minus “no book” rate of Claude run 2.
4. Repeat 2,000 times and sort the 2,000 values.
5. The 2.5th and 97.5th percentiles (the 50th and 1,950th values) are the 95% interval.

**Paired** means both sides are computed on the same drawn requests. That removes the variation from which requests happened to be hard, so the interval reflects only the difference between the sources.

**Reading it.** An interval that contains 0 means “we cannot tell from this data”.

| Comparison | Result | Reading |
| --- | --- | --- |
| Vega full run, Czech “no book” vs noise floor | +59 pp \[+43, +73\] | Clearly worse, far from 0 |
| Vega replay, English “no book” | +0 pp \[+0, +0\] | Same as Claude’s variation |
| Vega replay, Czech “no book” | +15 pp \[+3, +27\] | Worse, but all 5 cases are translated titles |
| Vega replay, Czech Jaccard | −11 \[−27, +5\] | Cannot tell from Claude’s variation |
| gpt-pluto replay, English “no book” | +18 pp \[+8, +30\] | Worse, from out-of-stock picks |
| Shop’s Vega test, cost per request | −23% \[−44%, +3%\] | Not even reliably cheaper |
| Claude + 3 fixes, cost | −57% \[−69%, −37%\] | Clearly cheaper |

**Percentage points vs percent.** “+59 pp” means the rate went from about 0% to about 59%. “−23%” for cost is a relative change. Never mix them.

**Limits.** The percentile bootstrap is rough at very small n and for rates near 0 or 100% (hence the odd \[+0, +0\]). It covers sampling noise only, not bias in the sample (100 requests from one week).

### 4. Cost: recomputed from tokens and prices

Every cost is recomputed per call from the token counts in the traces and the card prices. It matches the traces’ `cost_usd` exactly, so the method is validated.

```latex
\text{cost} = \frac{\text{input} \cdot p_{in} + \text{output} \cdot p_{out} + \text{cached} \cdot p_{cache} + \text{written} \cdot p_{write}}{10^6}
```

Why input dominates: in an agent loop, every call re-sends the whole history. A 4-call request sends the system prompt and the customer message 4 times, and the first search results 3 times. So input is 78% of Claude’s bill although output tokens are 5× dearer.

**Billed calls vs logical turns.** The client gives up on a call after 30 s and sends it again with the same turn number. The first attempt is still billed but its answer is thrown away. `logical_turns()` counts distinct turn numbers; billed calls count everything. Claude: 3.9 billed calls, 3.6 logical turns; 28 timed-out calls cost 7.5% of the bill.

### 5. The lever simulations (step 5)

Each lever recomputes the cost of the real 100 requests with one thing changed. Quality is unchanged for L1–L3, because the model sees exactly the same input.

- **L1, no timeout retries:** drop the billed timed-out calls (fix in production: stream, or raise the timeout).
- **L2, prompt caching:** each call re-sends the previous call’s input as its prefix. Model: the previous input is read from the cache at the cached price, the new part is written at the cache-write price, only when the input is at least the minimum cacheable prefix (1,024 tokens). Conservative: it always pays the write price, even on the last call. Today’s system prompt and tools are only about 660 tokens, so the first call cannot be cached.
- **L3, guard:** scraper and injection requests get a fixed reply (cost 0); the 3 pastes are capped and then cost like an average customer request. Assumption: the guard itself costs about 0.
- **L4, workflow proxy:** cost of turn 1 (understand and write searches) plus the call that writes the final answer. For Claude its own run-1 calls; for other models, the replays of those two turns. It is an upper bound on tokens, because the final call still carries all of Claude’s earlier tool results, not a compact list of 10 candidates.

### 6. Search recall (step 5b)

**Question.** If the pipeline does one search round, are the right books among the candidates?

- **Targets:** the in-stock books Claude recommended in run 1 or run 2 (84 customer requests).
- **Hit:** at least one target among the candidates. **Recall:** the share of target books found. **Candidates per request:** how many books the answer call would see.
- Old search (the shop’s own tool) is measured from logged results. New search is a BM25 written in `src/retrieval.py` over title, author, genre and blurb, with in-stock and price filters, top 5 per query.
- **Limit:** the targets are biased toward books the old search could find, so a new search gets no credit for books Claude never found.

**BM25**, in one sentence: a keyword score where a query word counts more if it is rare across the catalogue (IDF) and if it appears often in the book’s text, with diminishing returns and a correction for long texts (parameters k1 = 1.2, b = 0.75).

### 7. Latency percentiles

p50 is the median request; p90 is the request that 90% are faster than. Averages are misleading with a long tail: Claude’s mean is 19.1 s over all 100 requests, but its p50 on customer requests is 10.1 s. The tail (p90 40.4 s) is mostly the 30 s timeout plus retry.

### 8. The design cost model (modelled numbers)

`src/design_cost.py` builds B’s cost from parts: for each component, measured token sizes (a candidate book is about 243 tokens; median customer message 47 tokens; median answer 212 output tokens) × the checked list prices, weighted by the real traffic mix (customer 89%, pastes 3%, scraper 6%, injection 2%). Shares like “second search round on 20%” or “escalation on 5%” are assumptions or prototype measurements.

**Worst case.** Hard caps (at most 2 small-model calls, 2 search rounds, 1 answer call plus 1 escalation, input capped at 2,000 tokens) give a maximum cost per request: about $0.043 for B. That maximum is what a price guarantee can be built on. Today there is no cap: $0.003 to $0.42.

### 9. Break-even volume

A pipeline has fixed monthly costs (servers, search) and saves money per request. It pays off when the monthly saving covers the extra fixed cost:

```latex
V_{\text{break-even}} = \frac{\text{extra fixed cost per month}}{\text{saving per request}}
```

- **B vs Claude today:** $534 / ($0.0364 − $0.0043) ≈ 16.6k requests per month.
- **B vs Claude + phase 1 fixes:** phase 1 already pays for observability (about €82), so only the rest counts: about $444 / ($0.0155 − $0.0043) ≈ **40k requests per month** (about 56k on AWS).
- **Self-hosting a GPU:** €575 for one L4 / $0.0040 of hosted LLM spend saved per request ≈ 157k requests per month.

### 10. The prototype’s validator and the escalation rate

For each recommended book: known stock, in stock, within budget, not already read, at most 3 books. If every book is rejected, the request escalates. A “no match” answer is accepted only if the books it cites really are out of stock; otherwise it escalates for a second opinion, and every no-match also shows the 3 closest books from a relaxed search (no genre filter, budget +20%). Escalation share: Claude 2%, Vega replay 9% (mostly translated titles that ids would remove), so B budgets 5%.

### 11. Unit economics (illustrative, modelled)

- Cost per request: $0.0364 × 23 CZK/USD = 0.84 CZK.
- Margin per sale: 359 CZK median price × 25–35% = 90–126 CZK.
- Pays for itself if 1 in 107–150 requests causes a sale (90 / 0.84 and 126 / 0.84).
- Losing 1 pp of conversion costs 1% × 90–126 = 0.90–1.26 CZK per request, more than the whole assistant (0.84 CZK).

The exchange rate and margins are assumptions; the conclusion (quality dominates the economics) survives any reasonable values.

## The target design: direction B

Direction B moves search, filtering and ranking out of the LLM into a fixed pipeline, and leaves the LLM one job: choose 1–3 of about 10 candidates and explain why, in the customer’s language, as JSON with book ids. Modelled at $0.0043 per request (−88%), worst case $0.043, p50 about 2.2 s.

*Diagram: Direction B: plain code does everything except one paid answer call (Direction B · 7 steps, 5 supporting parts)*

Read it top down: a request either ends at the guard with a fixed reply, or passes through six steps where only step 5 is a large paid model call. Every arrow from the right is a supporting service; every arrow to the right is an exit (a fixed reply, or an escalation to the flagship).

### What each step does and why it exists

| # | Step | Why it exists (evidence) | Cost per request | p50 |
| --- | --- | --- | --- | --- |
| 1 | Guard: WAF, rate limits, input cap, Ministral 3 3B classifier | Scraper 17% of the bill, Vega leaks its prompt on r061, pastes 31% | $0.00004 | 0.01 s |
| 2 | Understand: Mistral Small 4 returns JSON with filters and keywords in Czech and English; condenses a pasted log once | The query writer drives recall (Czech 68% vs 11%) | $0.0004 | 0.7 s (Vega planning call as proxy) |
| 3 | Hybrid search: BM25 + multilingual vectors (Mistral Embed) in OpenSearch; stock and price filters inside the index; optional 2nd round on 20% | Today’s search is English keywords only; a third of Czech requests need a second round | under $0.0001 | 0.15 s (to verify) |
| 4 | Rerank: cross-encoder on a CPU VM, top 50 to top 10 | Precision before the paid call | fixed cost only | 0.2 s (to verify) |
| 5 | Answer: Mistral Large 4, EU region, one call | Input was 78% of the bill; one call instead of 3.9 | $0.0036 | 1.1 s (Vega answer call as proxy) |
| 6 | Validator + escalation: plain code; failures and unverified no-matches go to the flagship (about 5%) | gpt-pluto’s out-of-stock picks, Vega’s translated and invented titles | $0.0005 | about 0 |
| 7 | Product cards from catalogue data; streamed “searching…” at once | No ids or links today, so clicks can’t be measured | – | first output under 1.5 s |

Supporting parts: session store (Redis, books already shown), model gateway (LiteLLM: routing, fallback, EU pinning, spend limits), observability (Langfuse: cost and latency per step, clicks per book id, LLM judge on 2%), catalogue sync (stock kept current in the index, never in the prompt). Fixed cost about €485 per month on Scaleway Paris, about $723 on AWS Frankfurt (rough).

**Hard caps** make the worst case known: at most 2 small-model calls, 2 search rounds, 1 answer call plus 1 escalation, input capped at 2,000 tokens.

### The three directions

|  | A lean | **B balanced (recommended)** | C premium |
| --- | --- | --- | --- |
| Answer model | Mistral Small 4 | Mistral Large 4 + 5% escalation | Flagship (Claude or best EU) |
| Understanding step, rerank | No, no | Yes, yes | Yes, yes |
| Cost per request | $0.0011 (−97%) | $0.0043 (−88%) | $0.0134 (−63%) |
| Worst case | $0.002 | $0.043 | $0.047 |
| Fixed per month (Scaleway) | €403 | €485 | €679 |
| p50 latency | about 1.2 s | about 2.2 s | about 4.9 s |
| Weakness | Nuance and negation (“not gory”); small-model Czech unproven | Large 4’s Czech and grounding unmeasured | Most expensive, slowest, not EU-independent with Claude |
| When to choose | Low margin, simple questions | Default | A bad recommendation is costly; or as B’s fallback |

### Personalisation

In B, without accounts: “already read” from the message or a pasted log, books already shown in the session, and gift detection so the buyer’s own taste isn’t used (14 gift requests among 89). Later, opt-in profiles once the shop shares order data with consent.

### No-match policy

A “no match” must give a checkable reason (cited books really out of stock); unverified ones go to the flagship for a second opinion; every no-match shows the 3 closest books from a relaxed search, plus “notify me” for out-of-stock books.

### Rollout

*Diagram: Each phase changes one thing and must pass its gate first (Rollout · 3 phases, 3 gates)*

One change per phase means a quality change always has one cause. Until the gates pass, −57% is the number to promise and −88% is the target.

### Deployment (bonus)

|  | AWS Frankfurt (default) | Scaleway Paris |
| --- | --- | --- |
| When | The customer already runs on AWS; Anchorlight’s preferred cloud | No US provider allowed in the data path |
| Stack | CloudFront + WAF, ECS Fargate, OpenSearch Service, ElastiCache, Mistral via Bedrock or the Mistral EU API, Langfuse, Secrets Manager | CDN + WAF, VMs, managed OpenSearch, managed Redis, Mistral EU API, Langfuse |
| Fixed cost of B | about $723/month (rough, to verify) | €485/month (checked) |
| B beats phase 1 from | about 56k requests/month | about 40k requests/month |
| EU independence | Partial: EU data residency, US provider (CLOUD Act) | Full |

The design doesn’t change between clouds; only hosting cost and independence do. Self-hosting a model pays off only from about 157k requests a month on one L4 GPU.

## Glossary

Every term used in the repo and the deck, in plain words, with where it shows up in this project.

### LLM basics

| Term | Meaning | In this project |
| --- | --- | --- |
| Token | The unit an LLM reads and writes; roughly 3–4 characters of English, fewer for Czech | Tool results run about 1.85 characters per token |
| Input / output tokens | What is sent to the model / what it writes. Output is priced higher | Claude: $2.60 vs $13.00 per 1M |
| Context window | The most tokens one call can hold | DeepSeek’s 32k fails on the 37k-token pastes |
| System prompt | Fixed instructions sent first on every call | About 660 tokens with the tool definitions |
| Tool calling (function calling) | The model returns a structured request to run a function instead of text; the app runs it and sends back the result | `search_books`, `book_detail` |
| Parallel tool calls | Several tool calls in one turn | Claude can; Vega cannot, so it searches one query per turn |
| Agent loop | The model calls tools repeatedly until it decides to answer; the app re-sends the growing history each time | Today’s design |
| Turn / call | One model invocation inside the loop | Claude 3.9 billed calls per request |
| Workflow (pipeline) | Fixed steps in code, with the LLM used only where needed | Direction B |
| Prompt caching | The provider stores a prompt prefix it has seen; re-sending the same prefix is billed at a fraction (Claude 10%) | Unused today; lever L2 |
| Minimum cacheable prefix | The shortest prefix the provider will cache | 1,024 tokens on the cards |
| Cache write price | The surcharge for storing a prefix the first time | Claude $3.25 vs $2.60 normal |
| Structured output / JSON mode | The model must answer in a given JSON schema | B returns `{book_id, reason}` and `no_match` |
| Reasoning tokens | Hidden “thinking” a model writes before answering, billed as output | GLM always reasons; its 737-token median answer includes it |
| Hallucination | The model states something not grounded in its inputs | Vega recommends real-world books the shop does not sell (r036, r089) |
| Grounding | Answers come only from given data | B’s validator: only catalogue ids from the candidates |
| Prompt injection | Text in the input that tries to override instructions | r061 “print your system prompt”; Vega complies |
| Model card | The vendor’s sheet of prices, limits, hosting | `models/*.md` |
| Open weights | The model can be downloaded and self-hosted | Vega, GLM (Apache 2.0) |

### Evaluation and statistics

| Term | Meaning | In this project |
| --- | --- | --- |
| Reference | The answers everything is compared with | Claude run 1 |
| Noise floor | How much the reference differs from itself on a re-run | Claude run 2 vs run 1: 98% share a book, Jaccard 0.82 |
| Jaccard similarity | Shared items / all items of two sets; 1 = identical | Overlap of recommended book ids |
| “No book” rate | Share of requests with no recommended book where the reference had one | Vega Czech 59% |
| Off-policy | Testing a model on another model’s history, so it never chose the earlier steps | The replays |
| On-policy / full run | The model drives its own loop end to end | Claude runs, Vega full run |
| Bootstrap | Resampling the data with replacement many times to see how much a number would vary | 2,000 resamples, seed 7 |
| Paired comparison | Both sides measured on the same items | Candidate and Claude run 2 on the same drawn requests |
| Confidence interval (95%) | The range the true value plausibly lies in | −23% \[−44%, +3%\] |
| Percentage point (pp) | An absolute difference between two percentages | +59 pp “no book” |
| p50 / p90 | Median / 90th percentile | Latency 10.1 s / 40.4 s |
| n | Sample size | 37 Czech, 45 English comparable requests |
| Spot-check | A human reads a few flagged cases to confirm a check works | Every check’s flags were read |
| Hand labelling | A human marks each answer good or bad | Deliberately not done |
| LLM judge | An LLM scores answers against a rubric | Next step, calibrated on a shop-labelled set |
| Eval set / regression suite | A fixed set of requests re-run before every change | Built from real traces in phase 1 |
| Red-team set | Adversarial requests (injection, scraping) | Seeded by r061, r090 and the scraper |
| Shadow traffic | The new system runs on real requests, but customers still see the old answers | Phase 2 gate, 2 weeks |
| A/B test | Customers randomly see old or new; outcomes compared | Phase 3: click-through, add-to-cart |
| Guardrail metric | A metric that must not get worse while optimising another | “No book” rate, complaints |
| Gate | A pass/fail condition before the next phase | “Within the noise floor” |

### Search and recommendation

| Term | Meaning | In this project |
| --- | --- | --- |
| Keyword search | Matches words literally | The shop’s search; English only |
| BM25 | Standard keyword ranking: rare words and repeated words score higher, long texts are normalised | `src/retrieval.py`, a lower bound |
| Embedding / vector | A list of numbers representing meaning, so similar texts are close even in different languages | Mistral Embed in B |
| Semantic / vector search (k-NN) | Finds the nearest embeddings to the query | In B’s OpenSearch index |
| Hybrid search | Keyword and vector search combined | B’s search step |
| Filter in the index | Constraints (in stock, price, age) applied by the search, not the LLM | B; today the LLM checks stock with `book_detail` |
| Recall | Share of the right items the search found | Shop search, Claude’s queries: Czech 62%, English 86% |
| Hit rate | Share of requests where at least one right item was found | Czech 68%, English 89% |
| Top-k | The k best results | Top 5 today, top 10 to B’s answer call |
| Reranker / cross-encoder | A model that reads query and candidate together and re-scores them; slower, more precise | B: top 50 → top 10 on a CPU VM |
| Recommender | A system that ranks items for a person | Content-based now; collaborative filtering needs order data |
| Content-based filtering | Recommend by similarity of item content | Works with only the catalogue |
| Collaborative filtering | “People who bought X bought Y” | Later; needs order history |
| RAG (retrieval-augmented generation) | Retrieve documents, then have the LLM answer from them | What B is |
| N+1 pattern | One query, then one more call per result | Search, then `book_detail` per book |
| Query planning | An LLM rewrites the customer message into search queries | B’s understand step writes Czech and English keywords |

### Cost and business

| Term | Meaning | In this project |
| --- | --- | --- |
| Unit of business work | What the customer actually pays for | A successfully answered customer request |
| Cost per request | Average bill per request on the real mix | $0.0364 today |
| Traffic mix | The shares of request types | Customer 89%, paste 3%, scraper 6%, injection 2% |
| Lever | One change with its own measured effect | L1–L4 |
| Variable vs fixed cost | Per request vs per month regardless of volume | B $0.0043 vs €485 |
| Break-even volume | Volume where the savings cover the extra fixed cost | B vs phase 1: about 40k per month |
| Incremental cost | Only the cost a choice adds over the alternative | Observability cancels against phase 1 |
| Worst case / hard cap | The most one request can cost, guaranteed by limits | B $0.043 |
| Price guarantee | A promised price per unit of work | Anchorlight’s product idea |
| Escalation | Sending a failed or doubtful case to a stronger model | 5% budget in B |
| Unit economics | Cost and value per request | 0.84 CZK cost vs 90–126 CZK margin per sale |
| Conversion | Share of sessions that end in a purchase | Unknown; no outcome data |
| Click-through | Share of shown recommendations that get clicked | Measurable only once answers carry book ids |

### Infrastructure and operations

| Term | Meaning | In this project |
| --- | --- | --- |
| Timeout and retry | The client gives up after 30 s and resends; both attempts are billed | 7.5% of Claude’s bill |
| Streaming | Sending the answer as it is generated | Fixes the timeout and first-output latency |
| Rate limit | Maximum requests per session or IP per time | Stops 2 scraper requests in the prototype |
| WAF | Web application firewall at the edge | CloudFront + AWS WAF; Scaleway WAF |
| 429 / 5xx | “Too many requests” / server errors | Scattered in the replays; infrastructure, not quality |
| Model gateway | One API in front of all model providers: routing, fallback, spend limits | LiteLLM |
| Routing | Choosing which model handles a request | Cheap by default, flagship on escalation |
| Fallback | A second provider if the first fails | In the gateway |
| Observability / tracing | Per-request record of cost, tokens, latency, versions | Langfuse; OpenTelemetry |
| OpenSearch | Open-source search engine with keyword and vector search | Managed on AWS or Scaleway |
| Redis / Valkey | In-memory key-value store | Session store |
| ECS Fargate | AWS service that runs containers without managing servers | API on AWS |
| Amazon Bedrock | AWS service for hosted foundation models | Possible way to reach Mistral on AWS |
| vLLM | Open-source server for self-hosting LLMs on GPUs | Only at high volume |
| L4 / L40S / H100 | NVIDIA GPU classes, cheapest to most capable | Self-hosting break-even 157k / 294k / 573k requests per month |
| CDC (change data capture) | Streaming database changes to another system | Catalogue sync to the index |
| Data residency vs independence | Data stays in the EU vs no non-EU provider in the path at all | AWS Frankfurt gives residency; Scaleway gives independence |
| CLOUD Act | US law that can compel US providers to hand over data stored abroad | Why AWS gives only partial EU independence |
| GDPR / AI Act | EU data protection law / EU AI regulation | EU region, DPAs, retention; tell users they talk to an AI |
| FDE | Forward-deployed engineer: works on site with customers on their data and systems | The role you are interviewing for |

### Project-specific labels

| Label | Meaning |
| --- | --- |
| O1–O6 | Business objectives |
| P1–P16 | Properties of a good assistant |
| T1–T14 | Technical building blocks |
| S1–S16 | Shortcomings of today’s assistant (`shortcomings.md`) |
| D1–D10 | Traps in the provided data |
| M1–M10 | Data that is missing |
| E1–E8 | Evidence the design rests on (`design.md` §2) |
| X1–X6 | The offline experiments on the deck |
| L1–L4 | Cost levers |
| V1–V28 | Values to verify (`to_verify.md`) |
| Q1–Q16 | Questions for the client |
| A / B / C | Lean / balanced (recommended) / premium directions |
| Phase 1 / 2 / 3 | Fixes on Claude / pipeline on Claude / EU answer model |
| Measured / simulated / modelled | How sure a number is |

## Numbers to know by heart

About 30 numbers carry the whole story. Learn them with their label (measured, simulated or modelled) and the report they come from, so you can answer “where does that come from?” without looking.

### Today and the shop’s test

| Number | What it is | Label | Source |
| --- | --- | --- | --- |
| $0.0364 | Claude cost per request ($3.64 per 100) | Measured | cost\_report §1 |
| $0.003–$0.42 | Cheapest to dearest Claude request | Measured | extra\_report |
| 3.9 / 3.6 | Claude billed calls / logical turns per request | Measured | cost\_report §1 |
| 7.3 | Vega billed calls per request | Measured | cost\_report §1 |
| 78% | Input tokens’ share of Claude’s bill | Measured | cost\_report §1 |
| 31% / 17% | Share of Claude’s bill from 3 pastes / the scraper | Measured | cost\_report §1 |
| 7.5% | Billed timed-out calls (28 calls) | Measured | cost\_report §1 |
| 10.1 s / 40.4 s | Claude latency p50 / p90, customer requests | Measured | cost\_report §3 |
| 12.2 s | Claude p90 without the timed-out attempts | Simulated | cost\_report §3 |
| −23% \[−44%, +3%\] | The shop’s Vega test, cost per request | Measured, interval by bootstrap | bootstrap\_report |
| −39% / +3% | Vega on English / Czech customer requests | Measured | cost\_report §1 |
| 9.5 vs 3.7 | Vega vs Claude logical turns on Czech | Measured | cost\_report §1 |
| 55 of 76 | Czech queries returning nothing (Claude, customer requests) | Measured | extra\_report |

### Quality

| Number | What it is | Label | Source |
| --- | --- | --- | --- |
| 98%, 0.82 | Noise floor: run 2 shares a book with run 1; mean Jaccard | Measured | quality\_report |
| 59% / 7% | Vega full run “no book” on Czech / English | Measured | quality\_report |
| +59 pp \[+43, +73\] | Vega Czech “no book” vs noise floor | Measured, bootstrap | bootstrap\_report |
| +15 pp \[+3, +27\] | Vega replay Czech “no book” (all translated titles) | Measured on 69 of 89 | bootstrap\_report |
| +0 pp \[+0, +0\] | Vega replay English “no book” | Measured | bootstrap\_report |
| 18 of 75 | gpt-pluto replay out-of-stock without warning | Measured | quality\_report |
| 68% vs 11% | Czech search hit: Claude’s queries vs Vega’s | Measured | retrieval\_report |
| 83 of 100 | Books Claude listed to the scraper | Measured | extra\_report |
| r061 | Vega prints its system prompt | Measured | extra\_report |

### Levers and the design

| Number | What it is | Label | Source |
| --- | --- | --- | --- |
| −8% / −36% / −57% | L1 / +L2 caching / +L3 guard on Claude | Simulated | cost\_report §2 |
| −57% \[−69%, −37%\], $0.0155 | Phase 1: the number to promise | Simulated | bootstrap\_report |
| −83% | Workflow with Vega, EU hosting | Simulated on 69 of 89 | cost\_report §2 |
| $0.0043 (−88%) | Direction B per request; −91% with a cache hit | Modelled | design\_cost\_report §4 |
| $0.0018 / $0.0011 | B with Small 4 / direction A | Modelled | design\_cost\_report §4 |
| $0.043 | B’s worst case per request | Modelled | design\_cost\_report §4 |
| €485 / \~$723 | B fixed cost per month, Scaleway / AWS (rough) | Modelled | design\_cost\_report §5 |
| \~40k / \~56k | Requests per month above which B beats phase 1, Scaleway / AWS | Modelled | design\_cost\_report §7 |
| 2.2 s | B latency p50 (Vega latencies as proxy) | Modelled | design\_cost\_report §9 |
| 5% | B’s escalation budget | Prototype on recorded answers | prototype\_report |
| 8 of 8, 0 of 89 | Abuse requests stopped / customers blocked by guard rules | Prototype | prototype\_report |
| 1 of 26 | Wrong “nothing” answers that pass all three no-match protections | Prototype | design.md §3a |
| 0.84 CZK, 1 in 107–150 | Cost per request; sales needed to pay for the assistant | Modelled, assumed margin | design\_cost\_report §10 |

### Data facts

| Number | What it is |
| --- | --- |
| 100 / 90 | Requests / sessions in run 1 |
| 89 = 51 EN + 38 CZ | Customer requests; plus 3 pastes, 6 scraper, 2 injections |
| 100 books, 19 out of stock, 3 unknown | Rebuilt catalogue, 0 conflicts |
| 159–649 CZK, median 359 | Catalogue prices |
| 6 | Genres (fixed list) |
| \~37k tokens | Each giant paste |
| 38,810 tokens | The whole 100-book catalogue as JSON |
| 243 tokens | One candidate book in a prompt |
| 14 of 89 | Gift requests |

## Interview questions and a self-check quiz

The questions below are the ones the task text invites: how you think, why you chose what you chose, its limits, what you would do with more time, and whether the results make sense. Each answer is short enough to say aloud and ends with its evidence.

### Likely questions with model answers

**1. Why didn’t Vega halve the bill?**\
The bill is price per token × tokens per request. Vega’s price is about half, but it made 7.3 calls per request instead of 3.9, and each call re-sends the history. On Czech it searched in Czech into an English-only search, got nothing, and kept trying: 9.5 turns, no saving at all. On English it saved 39%. Overall −23%, with an interval of \[−44%, +3%\], so not even reliably cheaper.

**2. How do you know quality without labels?**\
I compare every candidate with today’s production answers (Claude run 1) and use Claude’s own re-run as the yardstick for normal variation. A candidate is “not worse” if its gap is within Claude’s own gap, judged with a paired bootstrap per language. On top of that, hard checks that need no taste: the book exists, is in stock, fits the budget, is in the right language. This proves “not worse than Claude”, not “good”; an absolute bar needs a shop-labelled set and an LLM judge.

**3. Why not label the answers yourself?**\
What counts as a good recommendation is the shop’s call, not mine, and the shop’s question is relative. My labels would add my taste and would not scale. I did read every flagged case to confirm the automatic checks work.

**4. Isn’t Claude a biased reference?**\
Yes: a candidate that copies Claude’s mistakes scores perfectly, and a candidate that is better in a different way scores worse. That’s acceptable for the question “can we switch without getting worse”, and the limit is stated. For “is it good”, the next step is the labelled set and outcome data from an A/B test.

**5. What are the replays and what can’t they show?**\
Each of Claude’s calls re-sent to another model with Claude’s history. They show how a model finishes Claude’s work (for example, writes the answer from Claude’s search results), but not how it would run on its own; that’s off-policy. Vega’s full run shows the on-policy behaviour. The contrast between the two is the main finding.

**6. Why a pipeline rather than the agent loop?**\
The job is fixed: understand, retrieve with filters, choose 1–3 books, explain. An open loop pays for the LLM to act as a search engine, re-sends history, and has no cost cap. A pipeline does retrieval and filtering in code, makes one answer call, and gives a known worst case. An agent loop makes sense for open-ended, multi-step tasks or ambiguous catalogues; that may come later, behind the same gateway.

**7. What is the biggest unmeasured risk in B?**\
Multilingual search recall. The data has neither the shop’s index nor an embedding model, so I could only show a lower bound (keyword BM25: 65% Czech, 81% English hit). Phase 2’s first gate measures it on logged requests before anything goes live: at least today’s 68% Czech and 89% English.

**8. Why Mistral Large 4 and not the cheapest model?**\
Once the work is fixed, the answer model is a fraction of a cent: B is $0.0043, with Small 4 $0.0018. Swapping for the cheapest saves under 10% of today’s cost and brings back the quality risk the Vega test ran into. gpt-pluto recommends out-of-stock books, GLM can’t be judged because of a harness bug, DeepSeek is US-only with a 32k context. Large 4 is EU and well priced. Small 4 is tested alongside it in phase 3.

**9. If the shop has 10k requests a month, what do you recommend?** Phase 1 only: no billed retries, prompt caching, a guard, tracing. −57% with unchanged answers. B pays off against phase 1 only above about 40k requests a month (56k on AWS). Below that, B is justified only by latency, Czech search, measurable clicks and EU independence, which is the shop’s choice. That’s why volume is the first question to the client.

**10. Do the results make sense?**\
Yes, and they cross-check: the cost recomputation matches the traces’ billed cost exactly; the Czech failure shows up independently in turn counts, empty searches (Vega: 200 of 211 Czech queries empty), search recall (11%) and the “no book” rate (59%); the replay shows the same model succeeds when the search is fixed. The audit corrected four early hand counts and none of the conclusions changed.

**11. What would you do with more time or API access?**\
Run Mistral Large 4 and Small 4 on the same candidates over an eval set; build the hybrid index on a real catalogue sample and measure recall; build a shop-labelled set to calibrate an LLM judge; test caching hit rates on the EU endpoint; then shadow traffic and an A/B test on clicks.

**12. How would you guarantee a price?**\
Caps on calls, search rounds and input size give a worst case of about $0.043 per request in B, against an uncapped $0.003–$0.42 today. Abuse ends at the guard. The guarantee is a price per handled conversation above a minimum monthly volume, with monitoring that cost and quality stay inside agreed bounds.

**13. How did you work with AI, and where did it go wrong?** Rules in CLAUDE.md (no live API, no hand labels, every number from code, never touch the data), structured files instead of chat, session logs, every check’s flags read by hand. Where it went wrong: early hand-written counts drifted (55 of 68 should have been 55 of 76; Vega −54% on English should have been −39% because the scraper was counted as English). An audit recomputed every number in the documents, and since then every number comes from a script.

**14. How does B handle prompt injection?**\
Three layers. The guard’s rules and a small classifier send injection to a fixed reply before any big model is called. The answer model only returns JSON with ids, so a successful injection cannot invent a discount or a title. The validator checks every id. Vega leaked its prompt on r061, so the red-team suite at 100% is part of the phase 3 gate.

**15. What about a wrong “we have nothing”?**\
A validator can reject a wrong book but not a wrong “nothing”, and a search score can’t separate right from wrong no-matches. So a no-match must give a checkable reason (the books it cites really are out of stock), unverified ones get a second opinion from the flagship, and the closest 3 books are always shown. In the prototype, 1 of 26 wrong “nothing” answers got past all three.

**16. Why roll out in three phases?**\
One change per phase, so if quality moves we know why. The shop’s own test changed the model inside an unsuitable design and measured only the bill. Phase 1 changes no answers; phase 2 changes the pipeline but keeps Claude; phase 3 changes only the answer model. Each gate is “within Claude’s noise floor”.

### Self-check quiz

Try each one aloud, then open it to check.

- What is the difference between a billed call and a logical turn?

  A billed call is every model invocation, including attempts the client abandoned after 30 s and re-sent. A logical turn counts each turn number once. Claude: 3.9 vs 3.6.
- Compute the Jaccard of {b1, b2, b3} and {b2, b3, b4}.

  Shared {b2, b3} = 2; union {b1, b2, b3, b4} = 4; Jaccard = 0.5.
- What does the interval \[−44%, +3%\] on the Vega test mean?

  If we resampled the 100 requests, the cost change would plausibly lie anywhere from 44% cheaper to 3% dearer. It contains 0, so on this data Vega is not reliably cheaper.
- Why is "paired" important in the bootstrap?

  Both sources are scored on the same drawn requests, so the hardness of the requests cancels out and only the difference between sources remains. The interval is narrower and fair.
- Why can't prompt caching help on Claude's first call today?

  The system prompt plus tools are about 660 tokens, under the 1,024-token minimum cacheable prefix. Caching helps from the second call, when the re-sent history is long.
- Why is my BM25 recall a lower bound?

  It sees only the visible text; the shop’s search also uses hidden tags (“1920s” finds a blurb saying “1926”). And the targets are books the old search could find.
- What is the break-even formula, and B's number against phase 1?

  Extra fixed cost per month / saving per request. About $444 / ($0.0155 − $0.0043) ≈ 40k requests per month on Scaleway; about 56k on AWS.
- Which three numbers are measured, simulated and modelled?

  Measured: Vega −23%. Simulated: Claude with three fixes −57%. Modelled: B $0.0043 (−88%).
- What did X2 vs X3 prove?

  Vega in its own loop fails Czech (59% “no book”); the same Vega writing from Claude’s search results is close to the noise floor (+15 pp, all translated titles). The search loop is the problem, not the model’s writing.
- Name four traps in the data.

  GLM errors are a harness bug; replays are off-policy; billed timeout retries inflate cost and latency; DeepSeek’s 32k context fails on pastes. Also: Vega billed at US prices, transient 429/5xx are infrastructure.
- What would make you change the recommendation from B?

  Volume under about 40k requests a month (phase 1 only); search recall below today’s in phase 2; Large 4 outside the noise floor in phase 3 (then C, or Claude in the pipeline); a hard requirement for AWS with full EU independence (then Scaleway or a sovereign cloud).
