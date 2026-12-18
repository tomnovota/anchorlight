# The bookshop assistant: cutting the bill without losing quality

A take-home for Anchorlight AI. The task is in [TASK.md](TASK.md): an online bookshop runs its recommendation assistant on `claude-sol-5`, tried `mistral-vega-3` to halve the bill, and didn't get anywhere near that. What next?

**I treated this as a real customer engagement, not as a 100-request exercise.** No decision relies on the data being small:
- the catalogue is assumed to be ~500k titles;
- fixed infrastructure and the break-even volume are counted;
- abuse traffic, EU data residency and a price guarantee are part of the design;
- every step of the rollout is gated on quality.

Where a decision really belonged to the client, the documents say so and state what I decided instead (see [Decisions made without the client](#decisions-made-without-the-client)).

The presentation is [presentation/deck.html](presentation/deck.html) (open it in a browser, ← → to move; PDF: [presentation/deck.pdf](presentation/deck.pdf)). It tells the case through the way I worked, in 10 sections and 61 slides, figures over text: highlights, the workflow and AI use, the task's constraints, the customer, the previous test, what's wrong today, data preparation, evaluation, the proposal, then limits, rollout and deployment. A short version (19 slides + 1 backup) is [presentation/deck_short.html](presentation/deck_short.html) ([PDF](presentation/deck_short.pdf)). The long version with all the details and the appendix (D1–D17) is [presentation/deck_long.html](presentation/deck_long.html) ([PDF](presentation/deck_long.pdf)), the backup for deep dives. This repo is the evidence behind it: **every number comes from code that can be re-run.**

---

## The answer in one table

**The model isn't what makes it expensive. The design is.** Today the LLM *is* the search engine: an open loop of searches against a search that only understands English, re-sending the whole history every turn. Vega, put into the same loop, searched in Czech, got nothing back, and kept looping.

| Step | Cost per request vs Claude today ($0.0364) | Quality | Status |
|---|---|---|---|
| The shop's Vega test | −23% [−44%, +3%], not reliably cheaper | Czech broken: "we have nothing" on 59% where Claude found a book | **measured** |
| **Phase 1:** quick fixes on Claude (no billed timeout retries, prompt caching, guard) | **−57% [−69%, −37%]** | Customer answers unchanged | **simulated** on the real token counts |
| Vega writing from Claude's search results (EU hosting) | −83% [−88%, −75%] | English within the noise floor; Czech +15 pp, all of it titles translated into Czech | **simulated** (69 of 89 requests) |
| **Direction B:** fixed pipeline + Mistral Large 4 (recommended) | **−88%**, p50 10 s → ~2 s, worst case capped at ~$0.043 | Unknown until gated: multilingual search recall and Large 4's answers aren't in the data | **modelled** |

**−57% is the number to promise, −88% is the target.** Each rollout phase has to stay within Claude's own run-to-run variation before the next one starts. Details: [design.md](design.md) §1.

**Volume decides.** Below ~40k requests/month (~56k on AWS), Claude + the phase 1 fixes is cheaper than any new pipeline. B is then justified by what phase 1 doesn't fix: latency, the Czech search, measurable clicks and EU independence. See [results/design_cost_report.md](results/design_cost_report.md).

---

## The recommendation: direction B

**Change the work first and the model last.** Search, filtering and ranking move out of the LLM into a fixed pipeline. The LLM keeps one job: choose 1–3 of about 10 candidates and say why, in the customer's language, as JSON with book ids. Full design: [design.md](design.md).

### The pipeline

```
customer message
  │
  ▼
[1 Guard] ── WAF, rate limits, 2,000-token input cap, small classifier (Ministral 3 3B) ──► fixed reply, no LLM
  │                                                                                          (scraper, injection, off-topic)
  ▼
[2 Understand] ── Mistral Small 4 → JSON: intent, language, budget, genre, age,
  │                CZ + EN keywords, "already read" titles, gift / recipient; a pasted log is condensed once
  ▼
[3 Hybrid search] ── keywords (BM25) + multilingual vectors (Mistral Embed) in OpenSearch;
  │                   in stock, price, age filtered inside the index; optional 2nd round if too few results
  ▼
[4 Rerank] ── cross-encoder on a CPU VM, top 50 → top 10; drops books already read or already shown
  │
  ▼
[5 Answer] ── Mistral Large 4 (EU), ONE call → {books: [{book_id, reason}], no_match: {reason, cited_ids}}
  │
  ▼
[6 Validator] ── plain code: ids among the candidates, in stock, within budget, 1–3 books;
  │               a "no match" must cite checkable reasons ──► fail or unverified: flagship second opinion (~5%)
  ▼
[7 Product cards] ── streamed "searching…" at once, then title, cover, price, link from the catalogue (never from the LLM)

alongside: session store (Redis) · model gateway (LiteLLM: routing, fallback, EU pinning, spend limits)
           · observability + eval (Langfuse) · catalogue sync (stock in the index, never in the prompt)
```

**Hard caps** give a known worst case per request, which a price guarantee needs: at most 2 small-model calls, 2 search rounds, 1 answer call + 1 escalation, input capped at 2,000 tokens.

**When the answer is "we have nothing".** A validator can reject a wrong book but not a wrong "nothing" (Vega's main failure). So a no-match must give a checkable reason (the cited books really are out of stock), unverified ones get a second opinion from the flagship, and every no-match still shows the 3 closest books. In the prototype, 1 of 26 wrong "nothing" answers got past all three ([design.md](design.md) §3a).

### Today vs direction B

| | Today (Claude agent loop) | Direction B | Evidence / status |
|---|---|---|---|
| How a request runs | Open loop: 3.9 billed calls, the whole history re-sent each call | Fixed steps; 1 answer call + 2 small calls | measured / design |
| Search | English keywords only: 55 of 76 Czech queries return nothing | Hybrid multilingual search, CZ + EN keywords written by the understanding step | measured / **recall unmeasured: phase 2 gate** |
| Stock check | The LLM calls `book_detail` once per candidate (N+1) | Filter inside the index | design |
| Output | Free markdown; titles sometimes translated; no ids or links | JSON book ids → product cards from catalogue data | design; validator tested in the prototype |
| Wrong books | gpt-pluto: 18 out-of-stock picks; Vega: invented and translated titles | Rejected by the validator (prototype: all of them) | prototype |
| Abuse | Claude lists 83 of 100 books to a scraper; Vega prints its system prompt | Guard: 8 of 8 abuse requests stopped, 0 of 89 customers blocked | prototype (rules tuned on these requests) |
| Memory | Stateless; repeats a book within a session (r069) | Session store: books already shown, preferences | design |
| Cost per request | $0.0364 | **$0.0043 (−88%)**; −91% with a prompt-cache hit; $0.0018 with Small 4 | measured / **modelled** |
| Worst case per request | Uncapped: $0.003–$0.42 | ~$0.043 | measured / modelled |
| Fixed cost per month | Unknown, counted as 0 | €485 Scaleway Paris (checked) / ~$723 AWS Frankfurt (rough) | modelled |
| At 100k requests/month, incl. fixed | $3,640 | ~$967 (−73%) Scaleway / ~$1,156 (−68%) AWS | modelled |
| Latency p50 / p90 | 10.1 s / 40.4 s (customer requests) | ~2.2 s p50 (Vega's call latencies as a proxy); first output < 1.5 s | measured / modelled |
| Hosting | US vendor | EU models; EU or US cloud provider (see below) | design |
| Quality control | None; the Vega test measured only the bill | Gates on Claude's noise floor; click tracking per book id; LLM judge on 2% | design |

**Alternatives.** The same pipeline with different parts switched on: **A lean** (Small 4, no understanding step or rerank: $0.0011, p50 ~1.2 s, weak on nuance) and **C premium** (flagship answers, more judging, HA: $0.0134, p50 ~4.9 s). B is recommended because it removes every failure measured in the data while staying EU-only ([design.md](design.md) §4).

**Why not the cheapest models in the study.** gpt-pluto recommends out-of-stock books, GLM can't be judged (harness bug), DeepSeek is US-only with a 32k context. Once the work is fixed, the answer model is a fraction of a cent, so a cheaper one saves under 10% of today's cost and brings back the quality risk.

### Implementation

**What exists: an offline prototype** ([prototype.md](prototype.md), `src/prototype.py`). It runs all 100 real requests through B. The steps without an LLM run for real; the two LLM steps replay answers already recorded in the traces (no live API calls in this analysis).

```bash
python3 src/prototype.py                                   # all 100 requests → results/prototype_report.md
python3 src/prototype.py --show r036 --answers vega_replay # one request, step by step
python3 src/prototype.py --show r052                       # the scraper, stopped by the rate limit
python3 src/prototype.py --show r015                       # a verified "no match" + the closest books
```

| Step | Prototype (this repo) | Production |
|---|---|---|
| Guard | Rules: bulk-listing wording, injection phrases, 2 requests per session in 60 s, input cap | CDN/WAF + rate limits per session/IP + input cap + small-LLM classifier, tested on a held-out red-team set |
| Understand | Claude's recorded first-turn queries + rules for budget, language, gift, "already read" | One Mistral Small 4 call → validated JSON |
| Search | BM25 over the 100 books rebuilt from the traces; in-stock and budget filters | OpenSearch: BM25 + Mistral Embed vectors + the shop's tags; filters in the index; ~500k titles |
| Rank | Best BM25 score, top 10 | Cross-encoder, top 50 → top 10, excludes books already shown |
| Answer | A recorded answer (Claude, Vega or gpt-pluto), titles mapped to ids | Mistral Large 4 returning ids directly (JSON schema), Small 4 as the cheaper comparison |
| Validator + escalation | Real; escalations counted and priced | Re-ask once, then the flagship via the gateway; logged with the reason |
| Cards | Built from `results/catalogue.json` | Rendered in the shop's frontend, streamed |
| Cost | Estimated from list prices: mean $0.0039/request | Billed per call, traced per request, dashboards and alerts |

The step functions (`guard`, `understand`, `search_and_rank`, `validate`, `cards`) are separate, so each can be swapped for its production version one at a time.

**Rollout: three phases, one change each, each with a gate** ([design.md](design.md) §6):

| Phase | Change | Cost/request | Gate before the next phase |
|---|---|---|---|
| 1. Quick fixes (weeks) | On Claude: no billed timeout retries (streaming / longer timeout), prompt caching, guard + input cap, per-request tracing, eval set from real traces | −57% | Answers within the noise floor; guard stops the 8 known abuse requests and blocks no customer |
| 2. Pipeline, Claude answers (1–2 months) | Components 1–7 + session store, gateway, observability, catalogue sync | about −63% variable | Search recall ≥ today (CZ 68%, EN 89%); "no book" and Jaccard within the noise floor; p50 ≤ 5 s, p90 ≤ 10 s; 2 weeks of shadow traffic |
| 3. EU answer model | Only the answer call: Claude → Mistral Large 4 (Small 4 compared) | −88% | Paired bootstrap within the noise floor in Czech and English; red-team suite 100%; then an A/B test on click-through and add-to-cart |

### Deployment

The design is cloud-agnostic: every component is a container, a managed open-source service, or an API behind the gateway. Anchorlight deploys into the customer's environment, so where it runs is the customer's choice ([design.md](design.md) §8).

![Request flow of the deployed design](presentation/figures/request_flow.svg)

One customer message, step by step:
1. **Front door** (CDN + firewall): rate limits and bot rules stop scrapers before any LLM call is paid.
2. **Our code** (API service, 2 stateless containers behind a load balancer): runs the pipeline from guard to validator and returns book cards.
3. **Search** (OpenSearch): keywords + multilingual vectors, so Czech queries find English-described books; only in-stock books.
4. **Memory** (Redis): books already shown in this chat; entries expire.
5. **LLM gateway** (LiteLLM): every model call goes through it; switching the model is configuration; spend limits and fallback live here.
6. **Catalogue sync**: stock and price changes from the shop's database reach the index on every change, plus a nightly full copy.
7. **Tracing** (Langfuse): cost, latency and clicks per request, for the quality gates and the price guarantee.

| Layer | AWS Frankfurt (default) | Scaleway Paris (maximum EU independence) |
|---|---|---|
| Edge | CloudFront + AWS WAF (rate-based rules, bot control) | CDN + WAF, rate limits |
| API service | ECS Fargate (2 tasks) behind an ALB; FastAPI, stateless | 2 VMs (PRO2-XXS) |
| LLM access | LiteLLM gateway → Mistral on Amazon Bedrock in an EU region if available, else the Mistral EU API | LiteLLM → Mistral EU API |
| Search | Amazon OpenSearch Service (BM25 + k-NN, filters) | Managed OpenSearch |
| Embeddings / rerank | Mistral Embed; cross-encoder on EC2 | Mistral Embed; cross-encoder on a CPU VM |
| Session store | ElastiCache (Redis / Valkey) | Managed Redis |
| Catalogue sync | EventBridge / Lambda on stock events + nightly batch via S3 | Scheduled job + stock events |
| Observability | OpenTelemetry → Langfuse on Fargate + CloudWatch / X-Ray | Langfuse on a VM + cloud metrics |
| CI/CD | GitHub Actions → ECR → ECS; Terraform / CDK; eval harness as a gate | GitHub Actions → registry → VMs |
| Secrets | Secrets Manager | Secret Manager |
| Fixed cost, B | ~$723/month (**rough**, to_verify V26) | €485/month (list prices checked) |
| B beats Claude + phase 1 from | ~56k requests/month | ~40k requests/month |
| EU independence | Partial: EU models and data residency, but a US provider (CLOUD Act) | Full |

**Self-hosting** a model (vLLM on a GPU) pays off only from ~157k requests/month on one L4 (small model only) to ~573k on one H100. Below that, the EU API is cheaper. **Compliance:** EU region, data processing agreements, retention limits, personal data redacted in logs; under the AI Act, customers are told they're talking to an AI.

---

## How to read this repo

The sections follow the long deck (`deck_long.html`).

| Deck section | Read | What's there |
|---|---|---|
| 0 · How I worked | [solution_steps.md](solution_steps.md), [ai_sessions.md](ai_sessions.md), [CLAUDE.md](CLAUDE.md) | Step log with planned vs actual time; 2–3 bullets per AI session; the project rules the AI worked under; the limits of the setup (no client, no API calls, small data) and how the method handled them |
| 1 · Initial scan | [notes.md](notes.md) | What was provided, first numbers, traps, the first brainstorm (kept as written, with later corrections marked) |
| 2 · Understanding the customer | [understand_customer.md](understand_customer.md) | Business objectives O1–O6 → metrics; 16 properties of a good assistant (P1–P16) and how today's scores; technical building blocks T1–T14; open questions for the client |
| 3 · What's wrong today | [shortcomings.md](shortcomings.md) §1, §2b | 16 shortcomings of the current assistant (S1–S16), each with evidence; what the shop's data lacks (M1–M10) |
| 4 · Data preparation | [shortcomings.md](shortcomings.md) §2, `src/catalogue.py`, `src/mentions.py`, `src/checks.py` | Traps in the data (D1–D10); the catalogue rebuilt from tool outputs; books parsed from free-text answers; automatic checks |
| 5 · Evaluation and experiments | [results/](results/) | Six offline experiments (X1–X6), how the metrics are computed (worked example r048), quality vs the noise floor, cost diagnosis and levers, search recall, error bars, abuse handling |
| 6 · The proposal | [design.md](design.md), [prototype.md](prototype.md), [to_verify.md](to_verify.md) | Architecture, three directions (lean / balanced / premium), cost per component, rollout gates, deployment (AWS / Scaleway); the offline prototype; every value not derived from the data, with its check status |
| 7 · Limits | [design.md](design.md) §9, [shortcomings.md](shortcomings.md) | What isn't proven, and the next steps |
| Appendix D1–D17 | the reports named on each slide | Deep dives for the discussion: the bootstrap, why Vega failed, the "no match" validator, the cost model and latency, search recall, working with AI, why not the cheapest models ([design.md](design.md) §4); then everything else in the repo as slides: the current assistant reconstructed, the cost diagnosis, technical building blocks T1–T14, the recommender and whole-catalogue baseline, other quality checks, B by component, personalisation, prototype vs production, risks, assumptions to verify |

### The results, report by report

All files in `results/` are generated by `./run_all.sh`.

| Report | Generated by | Question it answers |
|---|---|---|
| [quality_report.md](results/quality_report.md) | `checks.py`, `report_quality.py` | Per model and language: no book where Claude had one, overlap with Claude, out of stock without a warning, titles the shop doesn't sell, budget, language |
| [cost_report.md](results/cost_report.md) | `cost.py` | Where the money goes (by traffic slice); levers L1–L4 with their quality next to them; latency |
| [retrieval_report.md](results/retrieval_report.md) | `retrieval.py` | Does the search find the book Claude recommended? Who writes the query matters most |
| [extra_report.md](results/extra_report.md) | `extra_checks.py` | Brevity, repeats within a session, prompt leak / discount codes / scraper; facts quoted in the documents |
| [bootstrap_report.md](results/bootstrap_report.md) | `bootstrap.py` | 95% intervals: is a difference bigger than Claude's own variation? |
| [design_cost_report.md](results/design_cost_report.md) | `design_cost.py` | Cost per component of directions A/B/C, fixed infrastructure, break-even volumes, self-hosting, latency budget, unit economics (illustrative) |
| [prototype_report.md](results/prototype_report.md) | `prototype.py` | The offline prototype of B on the 100 real requests: guard, search, validator, "no match" policy, cost |

---

## How to run

The analysis uses **only the Python standard library** (Python 3.10+) and makes **no LLM API calls**. Everything comes from `data/`.

```bash
./run_all.sh          # regenerates every file in results/ (~15 s)
```

The order matters: catalogue → mentions → checks → quality → cost → retrieval → extra checks → bootstrap → design cost → prototype. A rerun reproduces `results/` byte for byte.

**Trace one request through the prototype pipeline** (a good live demo):

```bash
python3 src/prototype.py --show r036 --answers vega_replay
```

**The figures and the PDF** need matplotlib and Playwright ([requirements.txt](requirements.txt)):

```bash
uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt   # or: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
./presentation/export_pdf.sh     # src/figures.py → presentation/figures/*.svg, then deck.html → deck.pdf, deck_short.html → deck_short.pdf, deck_long.html → deck_long.pdf
```

## Repository layout

```
TASK.md                  the assignment
README.md                this file
CLAUDE.md                project rules and verified data facts (the AI's working instructions)
solution_steps.md        how the task was solved, step by step, with planned vs actual time
ai_sessions.md           2–3 bullets per AI session: main ideas, what I steered, what was verified by hand
notes.md                 first scan: what was provided, first findings, first brainstorm
understand_customer.md   objectives, properties P1–P16, current state, metrics, building blocks T1–T14
shortcomings.md          shortcomings of today's assistant (S), traps in the data (D), what's missing (M)
design.md                the recommended solution, alternatives, cost, rollout, deployment, risks
prototype.md             what the offline prototype does, what it shows, how it differs from production
to_verify.md             everything not derived from the data, with its check status
run_all.sh               regenerates results/
requirements.txt         matplotlib + playwright (figures and PDF only)

data/                    provided, never modified
  traces_A.jsonl           Claude run 1 (production, 5–11 Oct) and run 2 (re-sent, 14 Oct)
  traces_C.jsonl           the developer's Vega run of the same 100 requests
  replays.jsonl            each Claude turn re-sent to 4 other models
models/                  provided model cards

src/
  load.py                loaders; logical_turns() removes billed timeout retries
  catalogue.py           rebuilds the 100-book catalogue from tool outputs → results/catalogue.json
  mentions.py            which catalogue books each answer names → results/mentions.jsonl
  checks.py              automatic quality checks per answer → results/checks.jsonl
  report_quality.py      → results/quality_report.md
  cost.py                cost diagnosis, levers L1–L4, latency → results/cost_report.md
  retrieval.py           BM25 over the rebuilt catalogue, search recall → results/retrieval_report.md
  extra_checks.py        brevity, session repeats, abuse, documented facts → results/extra_report.md
  bootstrap.py           paired bootstrap intervals → results/bootstrap_report.md
  design_cost.py         cost and latency model of directions A/B/C → results/design_cost_report.md
  prototype.py           offline prototype of direction B → results/prototype_report.md, prototype_runs.jsonl
  figures.py             the deck's figures → presentation/figures/ (needs matplotlib)

results/                 generated; do not edit by hand
presentation/
  deck.html, deck.pdf    the main slides: 10 sections, 61 slides, figures over text (English; the talk is in Czech)
  deck_short.html/.pdf   the short version: 19 + 1 backup, one idea each
  deck_long.html/.pdf    the long version with every detail and appendix D1–D17
  figures/               SVG figures from src/figures.py
  export_pdf.sh          figures + PDF in one step
  notes.md               the presentation outline
```

---

## Method in brief

**Quality without labels.** What counts as a good recommendation is the shop's call, and the shop's question is relative ("cheaper without getting worse"). So:
- **Automatic checks** that must hold: the book exists, is sold by the shop, is in stock (or flagged as out of stock), fits the budget; the answer is in the customer's language; "more by this author" is answered correctly.
- **Agreement with Claude run 1, judged against Claude run 2.** Claude answered the same 100 requests twice, a week apart. Their difference (98% share a book, mean Jaccard 0.82) is how much a good answer varies on its own: the **noise floor**. A change passes if its gap to run 1 isn't bigger than run 2's, measured with a paired bootstrap, separately for Czech and English.
- **Limit:** this proves "not worse than Claude", not "good". The next step is a small set labelled by the shop, used to calibrate an LLM judge, and then outcomes (clicks, add-to-cart) once the answers carry book ids.

**Three kinds of numbers**, labelled throughout:
- **measured**: read directly from the recorded traces;
- **simulated**: today's traces recomputed under a change, using their real token counts and answers;
- **modelled**: list prices plus stated assumptions, for components that don't exist in the data. Every assumption is in [to_verify.md](to_verify.md).

**Cost levers measured on the real traffic.** One week's sample is 89 customer requests, 3 giant pasted reading logs (31% of the bill), a scraper session (17%) and 2 injection attempts. Billed timeout retries are 7.5% of the bill, and prompt caching is unused.

---

## Decisions made without the client

In a real engagement, these would be conversations with the client. Here, each became a decision of mine, stated where it's made.

| # | I'd ask / discuss | Why it matters | Decided without an answer |
|---|---|---|---|
| Q1 | Monthly volume, the real bill, budget, margin per sale | It decides A vs B vs "phase 1 only" | Today's $0.036/request is an aim, not a cap; volume shown as a break-even curve |
| Q2 | How were the 100 requests sampled? Anything filtered? | Representativeness | Treated as representative; bootstrap intervals everywhere |
| Q3 | Does the widget keep history, or did the export drop it? | Multi-turn design | Stateless today (every request is `[system, user]`); a session store in B |
| Q4 | What may we change: model, prompt, search, frontend? | The solution space | Everything; phase 1 needs configuration only |
| Q5 | Catalogue size and growth; a catalogue export and the search configuration | Prompt vs search design; rebuilding is lossy | ~500k titles; never the whole catalogue in the prompt; catalogue rebuilt from the traces |
| Q6 | What is a good recommendation? A small labelled set? Which failure hurts more? | An absolute quality bar; what the gates block | No hand labels; Claude + noise floor; a labelled set is the next step; a wrong "nothing" and an out-of-stock book are both hard failures |
| Q7 | Outcome data: clicks, purchases, ratings | Business value | None exist; book ids make them measurable; A/B test in phase 3 |
| Q8 | Latency expectations, streaming, cards in the frontend | Experience, UI | First output ≤ 1.5 s, p50 ≤ 5 s, p90 ≤ 10 s; cards assumed possible |
| Q9 | GDPR, data residency, EU independence | Model and cloud choice | EU models and EU hosting preferred |
| Q10 | Cloud and existing environment | Deployment, fixed cost | AWS Frankfurt by default; Scaleway Paris for full EU independence |
| Q11 | API access and a budget for new model runs | Testing Large 4 / Small 4 | Offline only; new runs are the phase 3 gate |
| Q12 | Policy on scrapers, bulk listing, prompt leaks | Guard rules | Block bulk listing, rate-limit, refuse injections |
| Q13 | Customer accounts, order history, consent | Personalisation | Not in B; an opt-in profile later (gift requests make purchase history misleading) |
| Q14 | Does the shop sell Czech editions? Must titles be verbatim? | Translated titles | Titles always come from the catalogue (ids), never written by the LLM |
| Q15 | How do you judge answer quality today? What must not get worse? | Their Vega test had no quality measure | No change is judged on cost alone; every cost number has its quality next to it |
| Q16 | May your traces go to an AI tool, and in which setup? | Confidentiality of customer messages | No NDA here, so a general AI tool; with a client: approval first, zero retention or models in their own cloud, personal data redacted |

---

## What isn't proven

- **Multilingual search recall is unmeasured.** The shop's index and an embedding model aren't in the data. My keyword search over the rebuilt catalogue is a lower bound, because the shop's search uses metadata the traces don't show.
- **Mistral Large 4 / Small 4 have no answers in the data.** Vega's replays are the closest proxy, and they cover 69 of 89 requests.
- **Quality means "not worse than Claude"**, not "good".
- **The sample is small:** 89 customer requests, 37 of them comparable in Czech, so the intervals are wide.
- **Infrastructure sizing and the AWS prices are estimates** ([to_verify.md](to_verify.md) V5a–V5e, V26–V28). The Mistral and Scaleway prices were checked by hand in December 2026.
- **The prototype's guard rules were written while looking at the same requests**, so production needs a held-out red-team set.

---

## How I worked with AI

Claude Code in VS Code throughout:
- **Project rules** in [CLAUDE.md](CLAUDE.md): no live API calls, no hand labels, every number from code, never modify `data/`.
- **Results in structured files** rather than in the chat.
- **Suggestions first**, then my steering, then the build.
- **Regular correctness checks:** flagged cases read by hand, full regeneration with `run_all.sh`, consistency passes.
- **A final audit** of every number in the documents against the raw data.

The session log is [ai_sessions.md](ai_sessions.md).

The final audit found early hand counts from the first scan that no code produced. All are now computed in `src/extra_checks.py` and corrected in the documents. None changed a conclusion.

| Early number | Corrected |
|---|---|
| "55 of 68" Czech queries return nothing | **55 of 76** (customer requests) |
| 318 `book_detail` calls | **285** (318 counted the calls inside timed-out attempts) |
| Vega "−54% on English" | **−39%** on English customer requests (−54% had counted the scraper as English) |
| Cost per request "$0.004–$0.40" | **$0.003–$0.42** |
| 17 answers offering a follow-up | **Confirmed**: 17, now defined in code |

**Confidentiality:** there was no NDA, so a general AI tool was acceptable. With a real client I would:
- get their approval first;
- use an enterprise or zero-retention setup, or models in the client's own cloud account;
- redact personal data from the traces;
- run local models where required.
