# The bookshop assistant: cutting the bill without losing quality

A take-home for Anchorlight AI. The task is in [TASK.md](TASK.md): an online bookshop runs its recommendation assistant on `claude-sol-5`, tried `mistral-vega-3` to halve the bill, and didn't get anywhere near that. What next?

**I treated this as a real customer engagement, not as a 100-request exercise.** No decision relies on the data being small:
- the catalogue is assumed to be ~500k titles;
- fixed infrastructure and the break-even volume are counted;
- abuse traffic, EU data residency and a price guarantee are part of the design;
- every step of the rollout is gated on quality.

Where a decision really belonged to the client, the documents say so and state what I decided instead (see [Decisions made without the client](#decisions-made-without-the-client)).

The presentation is [presentation/deck.html](presentation/deck.html) (open it in a browser, ← → to move), with a PDF copy at [presentation/deck.pdf](presentation/deck.pdf). This repo is the evidence behind it: **every number comes from code that can be re-run.**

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

## How to read this repo

The sections follow the deck.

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
./presentation/export_pdf.sh     # src/figures.py → presentation/figures/*.svg, then deck.html → deck.pdf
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
  deck.html, deck.pdf    the slides (English; the talk is in Czech)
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
