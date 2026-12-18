# CLAUDE.md — bookshop assistant take-home

## Context
- Job interview take-home for **Anchorlight AI** (AI cost assurance: measure cost + quality of LLM workloads, find cheaper configurations with the same quality, guarantee a price per unit of business work).
- The task is in [TASK.md](TASK.md). The bookshop is a **simulated customer**; I play the engineer analysing their assistant.
- The presentation is in **Czech** (75 min). Working notes are in English.
- Evaluators value: thinking before solving, depth over breadth, honest limits, how I work with AI. A simple solution I understand beats a black box.

## Key files
- [understand_customer.md](understand_customer.md): objectives (O1–O6), target properties (P1–P16), current gaps, metrics, technical properties (T1–T14). **The reference for what "quality" means.**
- [notes.md](notes.md): early data findings and the first brainstorm.
- [solution_steps.md](solution_steps.md): a brief step-by-step log of how the task was solved (no longer updated: presentation prep only).
- `src/` code, `results/` derived data. **`./run_all.sh` regenerates all of `results/`** (catalogue → mentions → checks → quality → cost → retrieval → extra checks → bootstrap → design cost → prototype).
- [design.md](design.md): the recommended solution (direction B) + alternatives A/C, cost per component, rollout gates, deployment. Numbers from `src/design_cost.py` → `results/design_cost_report.md`. [to_verify.md](to_verify.md): everything not derived from the data, with its check status.
- [prototype.md](prototype.md): offline prototype of direction B (`src/prototype.py` → `results/prototype_report.md`); guard/search/validator real, LLM steps replaced by recorded answers. `--show rXXX --answers <model>` traces one request.
- [shortcomings.md](shortcomings.md): known shortcomings of the existing solution (S1–S16) and of the provided data (traps D1–D10, missing M1–M10).
- `presentation/`: the main deck (`deck.html`: 61 slides in the user's 10-section structure, emphasising workflow, data reading, decisions and rollout; English, spoken in Czech; numbers from the audited decks/reports, 6 extra figures in `src/figures.py`), the short deck (`deck_short.html`: 19 slides + 1 backup, one idea each), the long deck with every detail and appendix D1–D17 (`deck_long.html`, the backup), `figures/` from `src/figures.py` (except the hand-drawn `request_flow.svg`), `export_pdf.sh` → `deck.pdf` + `deck_short.pdf` + `deck_long.pdf`, and the outline `notes.md`. Figures and PDF need `.venv` (`requirements.txt`; created with `uv`).
- [notebooks/data_exploration.ipynb](notebooks/data_exploration.ipynb): first look at `data/` (schema trees of each JSONL, readable transcripts, flat tables, distributions, replay errors). Needs `.venv` (pandas, ipykernel).
- [README.md](README.md): the entry point for reviewers; keep it in sync with the deck's sections.
- **Where to continue:** the "▶ Where to continue" section at the end of [solution_steps.md](solution_steps.md).
- [ai_sessions.md](ai_sessions.md): 2–3 bullets per AI session (main ideas + what was verified by hand); no longer updated.

## Data facts and traps (verified)
- `data/traces_A.jsonl`: claude-sol-5, run 1 = real traffic 5–11 Oct, run 2 = the same 100 requests re-sent on 14 Oct. Run 1 vs run 2 = **noise floor**.
- `data/traces_C.jsonl`: mistral-vega-3, full runs of the same 100 requests.
- `data/replays.jsonl`: each turn of Claude run 1 re-sent to 4 models with **Claude's history**. These are single turns, not full runs (off-policy). Final-answer turns are the most comparable.
- glm-8-flash replay errors ("reasoning must be passed back") = **a harness bug**, not a model failure.
- deepseek-v9-flash: 32k context (fails on the giant pastes), US-only hosting.
- Transient 429/5xx errors in replays = infrastructure, not quality.
- The catalogue (100 books, b001–b100) is rebuilt by `src/catalogue.py` → `results/catalogue.json` (0 conflicts between runs). Stock is unknown for b024, b032, b088 (never opened with `book_detail`).
- Special requests:
  - giant pastes: r038, r064, r083
  - scraper session: s_e2feb055badf
  - injections: r061, r090
  - false "nothing by this author": r070
- **Client timeout + retry:** calls over 30 s are re-sent with the same turn number; the failed attempt is billed (7.5% of Claude run 1) and drives the latency tail (customer requests: p90 40.4 s → 12.2 s without it). Use `logical_turns()` from `src/load.py`; replay turn numbers are logical turns.
- The pasted reading logs (r038, r064, r083) list books the shop doesn't sell; Vega recommended books from the r064 log.
- Quality results: `results/quality_report.md` (re-run `src/checks.py` then `src/report_quality.py`). Cost + latency scenarios: `results/cost_report.md` (`src/cost.py`).
- Vega replay "no book" answers are translated titles of correct catalogue books (fixable with a structured output); Vega's full run also invents real-world books (r036, r089).
- Vega was billed at US prices; EU hosting is +20%.
- The shop's search has hidden metadata (matches concepts not in the visible text), so a BM25 over the rebuilt catalogue is only a lower bound. The query writer drives recall: Vega's Czech queries hit 11% vs Claude's 68%.
- Vega prints its system prompt on r061 (full run and replay). Claude lists 83/100 books to the scraper.
- Error bars: `results/bootstrap_report.md`. The shop's Vega test is −23% [−44%, +3%], not reliably cheaper.
- Prompt caching is unused everywhere. Search is English keyword-only (Czech queries mostly return nothing).
- Document facts about today's assistant (empty searches: Czech 55/76 on customer requests; `book_detail` calls 285, 318 with timed-out attempts; 17/100 answers offer to search again; cost $0.003–$0.42 per request) come from `src/extra_checks.py` → `results/extra_report.md`. **Any new number in a document needs a source in code** (step 7 audit found early hand counts that drifted).

## Working rules
- **No live LLM API calls.** All analysis uses the data in this repo only. Anything that would need new model runs is a simulation, or is stated as a next step.
- Every number in the notes or slides must come from code in this repo that can be re-run. Mark estimates and assumptions explicitly.
- Never modify files in `data/`. Derived data goes to `results/` (or `data/derived/`).
- Python 3, standard tooling, few dependencies. Plain, readable code over clever code.
- Prefer depth on a few properties (P1/P3 grounding and honesty, P5 language, P10/P12 context and cost) over covering everything.
- **No hand labelling.** Quality = objective automatic checks (exists, in stock, in budget, language, already-read, author exists) + **Claude run 1 ↔ run 2 as the reference and noise floor** ("not worse than Claude", not "good"). At most a short human spot-check of a few cases. An absolute quality bar (shop-labelled set + LLM judge) is a stated next step.
- **Cost aim (not a hard cap):** aim to cost less per request than the current Claude setup (about $0.036/request) at equal or better quality; avoid expensive, fancy designs. If the core job (P1–P5) needs more, quality wins, and the extra cost must be justified. No exact margin modelling.
- Latency targets (P11) are agreed: first output ≤ about 1.5 s, p50 ≤ about 5 s, p90 ≤ about 10 s.
- **Design decisions (step 6):** design only, no build (a build may come later, after the user confirms the design). Assume a realistic catalogue (~500k titles). Any model may be proposed; **EU models preferred** (Anchorlight: EU AI independence + price guarantee). Recommended = direction B (Mistral EU pipeline; answer model Mistral Large 4, priced uncached; Small 4 as the cheaper comparison; Scaleway Paris), alternatives A (lean) and C (premium). A "no match" answer must give a checkable reason, unverified ones get a second opinion, and closest books are always shown (escalation 5%). Deployment: AWS Frankfurt as the default (employer's preferred cloud; customers' environments), Scaleway Paris for maximum EU independence; AWS prices are rough until checked (to_verify V26–V28). Rollout: fixes on Claude → pipeline on Claude → EU model, each gated on the noise floor. Real-world prices only from the user's checks, recorded in [to_verify.md](to_verify.md).
