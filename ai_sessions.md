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

## Session 5 — Design of the target solution (Claude Code)
- Brainstormed the design with AI before writing it. I steered it: design only, a realistic catalogue (not 100 books), EU models preferred, the cost of each part, three directions (lean / balanced / premium). Result: [design.md](design.md), recommended B (Mistral EU; first −82%, final −87% with Large 4, see below).
- AI's first cost estimate was too optimistic (it guessed a candidate book at ~100 tokens; measured from the data ≈ 243). The calculator also showed that **below a certain volume, Claude + quick fixes is cheaper than any new pipeline** (first ~60k requests/month; final ~40k on Scaleway, ~56k on AWS, with incremental cost). That changed the recommendation text.
- Everything not in the data is listed in [to_verify.md](to_verify.md). I checked the Mistral prices on the web (Small 4 $0.15/$0.60, EU +10%, no cached rate listed for Small 4) and fed them back; B barely moved, and a no-caching variant was added (both later replaced by the Large 4 numbers).
- A consistency pass found the same quantity quoted differently (3.5 vs 3.9 turns, two latency populations, a catalogue "18k tokens" guess that is really ~39k). The numbers now come from code.
- The user checked V3–V6 on the web (Mistral Large 4, Scaleway Paris, EU GPUs). B now uses Large 4, priced *uncached* until cache hits are measured (final −88%). The break-even uses incremental cost, as the user suggested (final: B vs Claude + fixes ~40k requests/month on Scaleway).
- Built an offline prototype ([prototype.md](prototype.md)): the real guard, search and validator on the 100 requests, with the LLM steps replaced by recorded answers. I checked its 7 Claude "escalations" by hand: they were correct "we have nothing" answers. That exposed a design gap: a validator can't catch a wrong "nothing", and search scores can't separate correct from wrong ones. Gift detection was spot-checked (14 requests).
- Closing the "no match" gap (my steer): a checkable reason, a second opinion for the rest, and the closest books shown anyway. Measured in the prototype: 1 of 26 wrong "nothing" answers gets past all three. I spotted that the "closest books" can be irrelevant (r015 mushrooms → an Alps guide), hence the relevance threshold.
- I noticed the employer prefers AWS. AI read the job ad: AWS is a candidate skill, and deployment happens in the customer's environment. So we added an AWS reference stack next to Scaleway; AWS prices are AI's rough estimates, listed in to_verify for me to check.

