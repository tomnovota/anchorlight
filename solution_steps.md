# How I solved the task, step by step

**Time budget.** The task suggests an evening or two, about 8–10 h. Each step has an **estimate** (planned) and an **actual** time (fill it in when the step is done).

| # | Step | Estimate | Actual |
|---|---|---|---|
| 1 | Overall scan of the repo and the problem | 1 h | ~1 h |
| 2 | Understanding the customer | 2 h | ~2 h |
| 3 | Data loading, catalogue rebuild, hand labels | 1.5 h (labels ~1 h) | |
| 4 | Offline evaluation harness + noise floor | 2 h | |
| 5 | Cost diagnosis + simulations (caching, turns, long inputs, models) | 2 h | |
| 6 | Recommendation + rollout + how we'd know | 1 h | |
| 7 | Presentation (Czech) + submission package | 2 h | |
| — | *Optional:* prototype of the target pipeline | *only if time* | |
| | **Total** | **~11.5 h** | **~3 h so far** |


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
