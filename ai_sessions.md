# AI sessions log

## Session 1 — Scan the problem and understand the customer (Claude Code)

- Explored the data with AI, then redirected it from jumping to solutions to first understanding the customer's product (objectives → target properties → current gaps).
- Key ideas: Vega fails on cost because of the workload and tools, not its price (−54% on English requests, 0% on Czech ones, because the search is English keywords only). Non-customer traffic and giant pastes ≈ 48% of the bill. Added personalization, a recommender in front of the LLM, and the technical building blocks T1–T14; decided to use no live API.
- Verified by hand: the language "mismatches" were false alarms, and the r070 failure (an existing book reported as missing) is real. Still unconfirmed: the latency targets, the margin, and whether the assistant really has no memory.
