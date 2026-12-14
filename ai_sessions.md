# AI sessions log

## Session 1 — Scan the problem and understand the customer (Claude Code)

- Explored the data with AI, then redirected it from jumping to solutions to first understanding the customer's product (objectives → target properties → current gaps).
- Key ideas: Vega fails on cost because of the workload and tools, not its price (−54% on English requests, 0% on Czech ones, because the search is English keywords only). Non-customer traffic and giant pastes ≈ 48% of the bill. Added personalization, a recommender in front of the LLM, and the technical building blocks T1–T14; decided to use no live API.
- Verified by hand: the language "mismatches" were false alarms, and the r070 failure (an existing book reported as missing) is real. Still unconfirmed: the latency targets, the margin, and whether the assistant really has no memory.

## Session 2 — Catalogue, checks and noise floor (Claude Code)
- Rebuilt the catalogue from tool outputs and built automatic quality checks. I steered away from hand labels: quality is objective checks + Claude run 1 as the reference, with run 2 as the noise floor.
- Key results: Vega's "we have nothing" in 59% of Czech requests is caused by its search loop (only 7% when it writes from Claude's search results). gpt-pluto recommends out-of-stock books without warning. A 30 s client timeout + retry costs 7.5% of the bill and causes the latency tail.
- Verified by hand: the flags of every check, which led to fixes for several false positives (Czech word order, titles skewing language detection, headings as titles). The gpt-pluto stock failures and the Vega r041 false "no other books by this author" are real.

## Session 3 — Cost diagnosis and lever simulations (Claude Code)
- Simulated offline levers on the real traffic, each with its quality next to it: no retries, caching and a guard give Claude −57% with the same answers; a workflow with Vega gives −83% at near-noise-floor quality, assuming good multilingual retrieval.
- Corrected AI's first workflow proxy (it ignored the call that plans the search) and added a quality column so a cheap but worse setup can't look like a win.
- Verified by hand: the caching formula on r001; Vega's "missing" Czech books are translated titles of real catalogue books (author + price match).

## Session 4 — Remaining offline measurements (Claude Code)
- Measured what was still possible from the data: search recall (the query writer matters more than the engine; English planning queries keep most of the recall), brevity, repeats in a session, abuse handling (Vega leaks its system prompt; Claude serves the scraper) and bootstrap error bars (the shop's Vega test isn't reliably cheaper).
- AI's first retrieval result ("my search is worse than the shop's") was investigated, not reported: the shop's search has hidden metadata, so my BM25 is only a lower bound.
- Verified by hand: search misses (r001 "1920s" → "1926"), the injection answers of every model, and that `run_all.sh` regenerates all results from scratch.
