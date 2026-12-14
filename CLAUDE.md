# CLAUDE.md — bookshop assistant take-home

## Context
- Job interview take-home for **Anchorlight AI** (AI cost assurance: measure cost + quality of LLM workloads, find cheaper configurations with the same quality, guarantee a price per unit of business work).
- The task is in [TASK.md](TASK.md). The bookshop is a **simulated customer**; I play the engineer analysing their assistant.
- The presentation is in **Czech** (75 min). Working notes are in English.
- Evaluators value: thinking before solving, depth over breadth, honest limits, how I work with AI. A simple solution I understand beats a black box.

## Key files
- [understand_customer.md](understand_customer.md): objectives (O1–O6), target properties (P1–P16), current gaps, metrics, technical properties (T1–T14). **The reference for what "quality" means.**
- [notes.md](notes.md): early data findings and the first brainstorm.
- [solution_steps.md](solution_steps.md): a brief step-by-step log of how the task was solved. **Add a step after each phase.**
- `src/` code, `results/` derived data. **`./run_all.sh` regenerates all of `results/`** (catalogue → mentions → checks → quality → cost → retrieval → extra checks → bootstrap).
- [shortcomings.md](shortcomings.md): known shortcomings of the existing solution (S1–S16) and of the provided data (traps D1–D10, missing M1–M10).
- `presentation/`: the user's own folder; don't touch unless asked.
- **Where to continue:** the "▶ Where to continue" section at the end of [solution_steps.md](solution_steps.md).
- [ai_sessions.md](ai_sessions.md): 2–3 bullets per AI session (main ideas + what was verified by hand). **Add an entry at the end of each session.**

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
- **Client timeout + retry:** calls over 30 s are re-sent with the same turn number; the failed attempt is billed (7.5% of Claude run 1) and drives the latency tail (p90 41 s → 13 s without it). Use `logical_turns()` from `src/load.py`; replay turn numbers are logical turns.
- The pasted reading logs (r038, r064, r083) list books the shop doesn't sell; Vega recommended books from the r064 log.
- Quality results: `results/quality_report.md` (re-run `src/checks.py` then `src/report_quality.py`). Cost + latency scenarios: `results/cost_report.md` (`src/cost.py`).
- Vega replay "no book" answers are translated titles of correct catalogue books (fixable with a structured output); Vega's full run also invents real-world books (r036, r089).
- Vega was billed at US prices; EU hosting is +20%.
- The shop's search has hidden metadata (matches concepts not in the visible text), so a BM25 over the rebuilt catalogue is only a lower bound. The query writer drives recall: Vega's Czech queries hit 11% vs Claude's 68%.
- Vega prints its system prompt on r061 (full run and replay). Claude lists 83/100 books to the scraper.
- Error bars: `results/bootstrap_report.md`. The shop's Vega test is −23% [−44%, +3%], not reliably cheaper.
- Prompt caching is unused everywhere. Search is English keyword-only (Czech queries mostly return nothing).

## Working rules
- **No live LLM API calls.** All analysis uses the data in this repo only. Anything that would need new model runs is a simulation, or is stated as a next step.
- Every number in the notes or slides must come from code in this repo that can be re-run. Mark estimates and assumptions explicitly.
- Never modify files in `data/`. Derived data goes to `results/` (or `data/derived/`).
- Python 3, standard tooling, few dependencies. Plain, readable code over clever code.
- Prefer depth on a few properties (P1/P3 grounding and honesty, P5 language, P10/P12 context and cost) over covering everything.
- **No hand labelling.** Quality = objective automatic checks (exists, in stock, in budget, language, already-read, author exists) + **Claude run 1 ↔ run 2 as the reference and noise floor** ("not worse than Claude", not "good"). At most a short human spot-check of a few cases. An absolute quality bar (shop-labelled set + LLM judge) is a stated next step.
- **Cost aim (not a hard cap):** aim to cost less per request than the current Claude setup (about $0.036/request) at equal or better quality; avoid expensive, fancy designs. If the core job (P1–P5) needs more, quality wins, and the extra cost must be justified. No exact margin modelling.
- Latency targets (P11) are agreed: first output ≤ about 1.5 s, p50 ≤ about 5 s, p90 ≤ about 10 s.
- A prototype of the target pipeline is optional, only if time remains.
