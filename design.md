# Design: the recommended bookshop assistant

The design the analysis leads to: what to build, what each part costs, how to roll it out, and how we'd know it works. The production system isn't built. An offline prototype of its deterministic parts runs on the 100 real requests: see [prototype.md](prototype.md).

- **Numbers** come from [results/design_cost_report.md](results/design_cost_report.md) (`src/design_cost.py`), [results/prototype_report.md](results/prototype_report.md) (`src/prototype.py`) and the earlier reports in `results/`.
- **Real-world prices**, checked in Dec 2026 and recorded in [to_verify.md](to_verify.md):
  - Mistral list prices: Large 4, Small 4, Ministral 3 3B and Embed, +10% for EU regional inference;
  - Scaleway Paris infrastructure (AWS Frankfurt prices are rough estimates, not yet checked).
- **Other values not in the data** are marked **(TO VERIFY)**.
- **Assumptions:** a realistic catalogue (about 500k titles, not the 100 in the data), EU hosting, and models not limited to the five in the study.

---

## 1. The answer to the shop's question

> "We tried mistral-vega-3, expecting to halve the bill, and it didn't get anywhere near that."

**The model isn't what makes it expensive. The design is.**
- Today the LLM *is* the search engine. It runs an open loop of searches against a search that only understands English, and re-sends the whole history on every turn.
- Putting a cheaper model into the same loop saved −23% [−44%, +3%], which isn't even reliably cheaper. It also broke Czech: Vega answers "we have nothing" on **59%** of Czech requests where Claude found a book.
- Vega's failure is mostly in the **search loop**: it writes Czech queries, the English-only search returns nothing, and Vega says "we have nothing". When the replays give it Claude's search results instead:
  - **English:** within Claude's own run-to-run variation ("no book" +0 pp [+0, +0], Jaccard −5 [−12, +2]).
  - **Czech:** "no book" +15 pp [+3, +27], **outside** the noise floor, though far below the 59% of its own loop. In all 5 cases Vega named the very books Claude picked, with their titles translated into Czech (r026, r030, r048, r073, r080; author and price match). So Vega chose the same books as Claude but renamed them, and returning book ids instead of titles removes this error. That this fix works is expected but **not measured**; the phase 3 gate tests it (§6).
  - **Not covered:** the replays score only the 69 of 89 customer requests where Vega gave a final answer. In the other 20 it asked for another search. In the pipeline it must answer from the candidates, so those 20 are untested.

**So change the work first and the model last:**
- move search, filtering and ranking out of the LLM into a fixed pipeline;
- leave the LLM one job: choose from about 10 candidates and explain the choice, in the customer's language, as structured output;
- then switch that one call to an EU model behind a quality gate.

**Result, by how sure we are.** Each number is either *measured* (in the recorded traces), *simulated* (recomputed from the real token counts and answers of the 100 requests) or *modelled* (list prices plus assumptions, for parts that don't exist in the data).

| Step | Cost per request vs Claude today ($0.0364) | Quality | Latency p50 | Status |
|---|---|---|---|---|
| The shop's Vega test (Vega in the same loop) | −23% [−44%, +3%] | Czech broken: "no book" 59% where Claude found one | 4.7 s | **Measured** |
| **Phase 1:** quick fixes on Claude (no billed retries, caching, guard) | **−57% [−69%, −37%]** | Customer answers unchanged: the fixes don't touch what the model sees | 9.5 s (p90 40.4 → 12.2 s) | **Simulated** |
| Workflow with Vega writing from Claude's candidates | −83% [−88%, −75%] (EU hosting) | English within the noise floor; Czech +15 pp, all translated titles (see above) | 1.8 s | **Simulated** on 69/89 requests |
| **Direction B:** pipeline + Mistral Large 4 (recommended) | **−88%** ($0.0043); −91% if the prompt cache hits | **Unknown.** Two things the data can't test: multilingual search recall and Large 4's answers | ~2.2 s | **Modelled** |

What B adds beyond the per-request price:

| | Claude today | B | Status |
|---|---|---|---|
| Incl. fixed infrastructure, at 100k requests/month | | about −73% on Scaleway (€485/month); −68% on AWS (~$723/month) | Modelled; Scaleway prices checked, AWS rough |
| Below which volume Claude + phase 1 fixes is cheaper | | ~40k requests/month on Scaleway, ~56k on AWS (§4) | Modelled |
| Worst case per request | uncapped ($0.003–$0.42) | **capped at about $0.043** | Today measured, B modelled |
| Hosting | US vendor | **EU only** | Design choice |

**Closing the gap from modelled to measured** is what the rollout does (§6). Each phase has to pass a gate on Claude's own noise floor before the next one starts:
- **Phase 1** can ship on what we already know.
- **Phase 2** must first show multilingual search recall at least as good as today's (CZ 68%, EN 89%) on logged requests.
- **Phase 3** must show Large 4, on the same candidates and with book ids, within the noise floor in both languages.

Until then, −57% is the number to promise and −88% is the target.

---

## 2. What the design rests on (evidence from the data)

| # | Finding | Source | Design consequence |
|---|---|---|---|
| E1 | Billed timeout retries (7.5%), no caching, no guard: fixing them gives −57% with unchanged answers | `cost_report.md` | Phase 1: quick, no quality risk |
| E2 | The input is 78% of the bill; the agent loop averages 3.9 billed calls (3.6 turns without retries) and re-sends the history | `cost_report.md` | Fixed pipeline, one answer call |
| E3 | Search is English keyword only; the query writer drives recall (Czech: Claude 68%, Vega 11%) | `retrieval_report.md` | Multilingual hybrid search; the understanding step writes the CZ + EN keywords |
| E4 | One search round isn't enough for about a third of Czech requests | `retrieval_report.md` | One optional second round |
| E5 | Vega replay "no book" = translated titles of correct books; gpt-pluto recommends out-of-stock books | `quality_report.md`, `prototype_report.md` | **Structured output** (book ids) + validator: titles, prices and stock come from the catalogue |
| E6 | Vega prints its system prompt (r061); Claude lists 83 books to a scraper; 3 pasted logs = 31% of the bill | `extra_report.md`, `cost_report.md` | Guard in front of every model; input cap. The prototype's rules catch all 8 abuse requests and no customer |
| E7 | Claude run 1 ↔ run 2 is a usable noise floor (98% share a book, Jaccard 0.82) | `bootstrap_report.md` | Release gates are "within the noise floor" |
| E8 | A validator catches a wrong book but not a wrong "we have nothing"; a search score can't tell a correct "nothing" from a wrong one | `prototype_report.md` | A "no match" must give a checkable reason; unverified ones get a second opinion; every no-match still shows the closest books (§3a) |

---

## 3. Target architecture

```
customer message
  │
  ▼
[1 Guard] ── WAF, rate limits, input cap, small-LLM classifier ──────────► fixed reply (scraper, injection, off-topic)
  │
  ▼
[2 Understand] ── small EU LLM → JSON: intent, language, filters (budget, genre, age),
  │                CZ + EN keywords, "already read" titles, gift / recipient
  ▼
[3 Search] ── hybrid: keywords + multilingual vectors; filters in the index (in stock, price, age)
  │            optional 2nd round if too few results
  ▼
[4 Rerank] ── cross-encoder, top 50 → top 10; drops already read / already shown
  │
  ▼
[5 Answer] ── one call, EU model, rules prefix → JSON {books: [{book_id, reason}], no_match: {reason, cited_ids}}
  │
  ▼
[6 Validator] ── ids among the candidates, in stock, within budget, 1–3 books; checks a "no match" reason ─► fail / unverified: escalate
  │
  ▼
[7 UI] ── streamed status, then product cards built from catalogue data (title, cover, price, link)

alongside: [8 Session store]  [9 Gateway: routing, fallback, budgets]  [10 Observability + eval]  [11 Catalogue sync]
```

**Hard caps** (the basis of a price guarantee):
- at most 2 small-LLM calls, 2 search rounds and 1 answer call per request (+1 escalation);
- input capped at 2,000 tokens (TO VERIFY).

### Components: what, why, technology, cost, latency

- **Variable cost:** per customer request (`design_cost_report.md` §3).
- **Fixed cost:** per month at Scaleway Paris list prices, 730 h, before tax (§5 of the report).

| # | Component | What it does | Why (evidence) | Technology (EU first) | Variable | Fixed / month | p50 latency |
|---|---|---|---|---|---|---|---|
| 1 | **Guard** | Rate limits, bot detection, input cap; a small classifier for injection, off-topic and bulk listing | E6 | CDN/WAF of the EU cloud; Ministral 3 3B | $0.00004 | in the WAF plan | 0.01 s (runs in parallel with 2) |
| 2 | **Understand** | Turns the message into a search plan (JSON), condenses a pasted reading log once | E3, E6 | Mistral Small 4, structured output | $0.0004 | – | 0.7 s (proxy: Vega's planning call) |
| 3 | **Hybrid search** | BM25 + multilingual vectors over title, author, blurb, tags; hard filters in the index | E3, E4 | Managed OpenSearch (4 vCPU / 16 GB + 100 GB; sizing TO VERIFY); Mistral Embed | <$0.00001 | €154 | 0.15 s (TO VERIFY) |
| 4 | **Rerank** | Orders 50 → 10; exclusions (read, shown) | Precision before the paid call | Open multilingual cross-encoder on a CPU VM (PRO2-XS) | – | €82 | 0.2 s (TO VERIFY) |
| 5 | **Answer** | Chooses 1–3 of the 10 candidates and writes a short reason in the customer's language, or says "no match" with a reason | E2, E5 | **Mistral Large 4**, EU region; 1,500-token rules prefix (cache saving counted only once measured) | $0.0036 | – | 1.1 s (proxy: Vega's answer call) |
| 6 | **Validator + escalation** | Rejects ids not among the candidates, out of stock or over budget; checks the reason of a "no match" (§3a); escalates failures and unverified no-matches (~5%) to the flagship | E5, E8 | Plain code; flagship via the gateway | $0.0005 | – | ~0 (+ an escalated call) |
| 7 | **Streaming UI + cards** | "Searching…" at once, then cards from catalogue data | P11 latency, clicks become measurable | The shop's frontend | – | – | first output < 1.5 s |
| 8 | **Session store** | Books shown and preferences in this session, with expiry | S10 (r069 repeats books) | Managed Redis (RED1-MICRO) | – | €35 | ~0 |
| 9 | **Model gateway** | Provider-agnostic calls, fallback, EU pinning, spend limits | Vendor independence, price guarantee | LiteLLM (open source, self-hosted) | – | in the app VMs | ~0 |
| 10 | **Observability + eval** | Per-request cost, tokens, latency, versions; click events per book id; LLM judge on 2% | S14, gates in §6 | Langfuse (Berlin, open source, self-hosted) | $0.0002 | €82 (TO VERIFY) | – |
| 11 | **Catalogue sync** | Shop DB → embeddings → index, stock updated in near real time | Stock must never come from the LLM | Batch job / change data capture | – | in the app VMs | – |
| | App VMs (API, gateway, jobs) | | | 2 × PRO2-XXS | | €82 | |
| | Disks, load balancer, backups, network | | | | | €50 (TO VERIFY) | |
| | **Total B** | | | | **$0.0043 / request** on the real traffic mix | **€485 (~$534)** | **~2.2 s** |

**One-off cost:** embedding a 500k-book catalogue costs about $13.

**How the answer model was chosen.** Mistral Large 4 is the first model to test:
- Mistral publishes a cached-input price for it ($0.70 in, $0.07 cached, $2.10 out per 1M tokens, +10% EU).
- Its list price is well below the Vega card, so B dropped from $0.0066 (priced at the Vega card) to $0.0043.
- **Small 4 is the cheaper comparison** ($0.0018/request, −95%). Run both on the same candidates. If Small 4 passes the Czech eval, B gets cheaper still.
- The **baseline is uncached:** a full cache hit saves about $0.001 per answer (about $1 per 1,000 answers). We count it only once the EU endpoint reports cache hits (to_verify V4).

### 3a. When the answer is "we have nothing"

**The gap.** A validator can reject a wrong book, but not a wrong "we have nothing". That is Vega's main failure (59% of Czech requests in its own loop). A search score doesn't help: in the prototype, correct "nothing" answers have best candidate scores of 3.1–4.9, wrong ones 0.0–11.0.

**The policy.** It costs little, because "no match" is rare:
1. **The answer must give a checkable reason.** The JSON has `no_match: {reason, cited_ids}`:
   - "out_of_stock" must cite the matching books, and the validator checks that they really are out of stock;
   - in production, "not_sold" (e.g. poetry) can be checked against the category counts in the index, and "over_budget" against the cheapest matching book.
2. **Unverified "no match" answers get a second opinion:** the flagship sees the same candidates.
3. **Never a dead end:**
   - every "no match" shows the closest books from a relaxed search (no genre filter, budget +20%), only above a relevance threshold;
   - cited out-of-stock books get a "notify me when it's back" card.

**What the prototype measured** (`prototype_report.md` §3; production would use JSON instead of parsed text):

| Answers from | "no match" answers | verified | sent for a second opinion | wrong ones (Claude found a book) | wrong ones the customer still sees the right book for (in the alternatives) | wrong and unprotected |
|---|---|---|---|---|---|---|
| Claude run 1 | 7 | 5 | 2 | 2 | 1 | 0 |
| Vega, old agent loop | 28 | 4 | 24 | 23 | 12 | 1 (r077) |
| Vega replay | 1 | 1 | 0 | 0 | 0 | 0 |
| gpt-pluto replay | 2 | 0 | 2 | 1 | 1 | 0 |

- Escalations in total fall to Claude 2% and Vega replay 9%; 6 of Vega's 7 are translated titles that JSON ids remove. So B's escalation budget is **5%**.
- **Limits:**
  - a verified reason can still hide an in-stock alternative: 3 wrong answers (1 Claude, 2 Vega loop) cite books that really are out of stock;
  - the alternatives from a keyword search can be irrelevant (r015: mushrooms → an Alps walking guide), hence the relevance threshold.

---

## 4. Three directions

All three use the same pipeline; they differ in which parts are switched on and which model writes the answer.

| | **A. Lean** | **B. Balanced (recommended)** | **C. Premium quality and safety** |
|---|---|---|---|
| Guard | rules + WAF | + small-LLM classifier | + the same; red-team suite in CI |
| Understanding | none: the raw message is embedded | Mistral Small 4 | Mistral Small 4 |
| Second search round | no | 20% of requests (assumed) | 30% (assumed) |
| Rerank | no (20 candidates to the answer call) | yes (10 candidates) | yes (15 candidates) |
| Answer model | Mistral Small 4 | Mistral Large 4 + 5% escalation to the flagship | flagship (Claude, or the best EU flagship) |
| Monitoring | deterministic checks | + LLM judge on 2% | + LLM judge on 10%, human review queue |
| Infrastructure | single nodes, no reranker | single nodes + reranker | + second search node, 3-node Redis (HA) |
| **$/request (traffic mix)** | **$0.0011 (−97%)** | **$0.0043 (−88%)**; −91% with a cache hit | **$0.0134 (−63%)** |
| Worst case $/request | $0.002 | $0.043 | $0.047 |
| Fixed / month: Scaleway (checked) / AWS (rough) | €403 / ~$583 | €485 / ~$723 | €679 / ~$936 |
| At 10k / 100k / 1M requests/month (Scaleway) | +25% / −85% / −96% | +59% / −73% / −87% | +142% / −43% / −61% |
| p50 latency | ~1.2 s | ~2.2 s | ~4.9 s (borderline) |
| EU independence | full, can be self-hosted | full | only with an EU flagship; Claude in an EU region gives data residency, not independence |
| **Shortcomings** | Weak on nuance and negation ("not gory", "he's read X") without an understanding step; a small model's Czech writing is unproven; a small model is easier to inject (the JSON contract limits the damage) | Large 4's Czech and its grounding are unmeasured (only Vega's replays are); it needs the guard (Vega leaked its prompt); the 5% escalation is measured on recorded answers only | Most expensive; slowest; still needs the guard and the validator |

**Why B:**
- It removes every failure we measured: the Czech search, translated titles, out-of-stock books, prompt leak and scraping. The prototype shows the validator and guard doing this on the real requests.
- The one remaining LLM call, given good candidates, wrote answers within Claude's noise floor in English (Vega replays). In Czech it was 15 pp outside, entirely because it translated book titles, which book ids remove (measured on 69 of 89 requests; §1).
- The flagship stays as a second opinion for failures and "no match" answers.
- It's EU only.

**When to choose A or C:**
- **A:** a shop with a very low margin per request, where most questions are simple ("more by this author", "under 300 CZK"). Some of these can skip the LLM entirely with a template answer.
- **C:** a shop where a bad recommendation is costly (a premium brand, children's books), or as the fallback inside B.

**Volume matters.** The break-even uses incremental cost: the fixed cost a direction adds over the alternative, divided by its per-request saving (`design_cost_report.md` §7). Against phase 1, observability cancels, because phase 1 adds tracing too.

| Volume (requests/month) above which the direction is cheaper than | A | B | C |
|---|---|---|---|
| Claude today ($0.0364), Scaleway / AWS | ~13k / ~17k | ~17k / ~23k | ~32k / ~41k |
| Claude + phase 1 fixes ($0.0155), Scaleway / AWS | ~25k / ~34k | **~40k / ~56k** | ~307k / ~391k |

- **Below about 40k requests/month (about 56k on AWS), phase 1 alone (Claude + fixes) is the cheapest option.** In that case B is justified by what phase 1 doesn't fix, not by cost:
  - latency (p50 9.5 s → about 2.2 s);
  - the Czech search;
  - structured output, which makes clicks measurable;
  - EU independence.
- The shop's current hosting costs are unknown and counted as 0. If B replaces some of them, for example the shop's current search, the break-even drops.
- The shop hasn't told us its volume, so this is the first question to ask.

**Self-hosting** would remove B's hosted spend on the answer, understanding and guard calls ($0.0040/request). It pays off from about **157k requests/month on one L4** (€575), **294k on one L40S** (€1,073) and **573k on one H100** (€2,093). Two GPUs double these. Whether the chosen model fits on one GPU and meets the latency target is a test, not an assumption. An L4 fits only a small model, not Large 4. Below these volumes, the EU API is the better choice.

**Why not the cheapest models in the study?** On the two-call workflow they look cheapest (`bootstrap_report.md`: gpt-pluto −93%, GLM −98%, DeepSeek −99%), but none passes the quality or hosting bar:

| Model | Workflow cost vs today | What stops it |
|---|---|---|
| gpt-pluto | −93% [−95%, −89%] | Recommends out-of-stock books without a warning in 18 answers; English "no book" +18 pp [+8, +30] vs the noise floor (`quality_report.md`, `bootstrap_report.md`) |
| glm-8-flash | −98% | Can't be judged: 18 of its final-turn replays failed on a harness bug ("reasoning must be passed back"), 49 of 89 customer requests answered; workflow p50 9.1 s, above the 5 s target (`cost_report.md` §3) |
| deepseek-v9-flash | −99% | 32k context (fails on the pasted logs), US-only hosting, Czech "not stated" on the card; answered only 29 of 89 customer requests at the final turn |

And the gain left is small. Once the design is fixed, the answer model is a fraction of a cent: B costs $0.0043 per request, B with Small 4 $0.0018, lean A $0.0011 (`design_cost_report.md` §4). Swapping B's answer model for the cheapest one could save at most about $0.003 per request, under 10% of today's cost, and it would bring the same quality risk the shop's Vega test ran into. GLM and gpt-pluto (EU hosting available) stay candidates for the phase 3 gate once a fixed harness can judge them.

---

## 5. Personalisation: what is in, what is later

- **In B (no account data needed):**
  - "already read" taken from the message or a pasted log (condensed once, never re-sent);
  - books already shown in the session;
  - **recognising a gift request**, so the buyer's own taste isn't used as the signal. The prototype's rules find 14 gift requests among the 89 customer requests.

  Measurable on r038, r064 and r083. In r064, Vega recommended titles from the customer's own reading log; the shop doesn't sell them, and the prototype's validator rejects all three.
- **Later (in C or after phase 3):** an opt-in customer profile (purchase history, a separate profile per gift recipient). The data has no customer identity, and gift requests make purchase history misleading. It needs consent and the shop's order data first.

---

## 6. Rollout: three phases, one change each, each with a gate

Each phase changes one thing, so if quality moves we know why. The shop's own Vega test changed the model inside an unsuitable design, measured only the bill, and drew the wrong conclusion.

| Phase | Change | Expected cost/request | Gate to pass before the next phase |
|---|---|---|---|
| **1. Quick fixes** (weeks) | On Claude: no billed timeout retries (streaming / a longer timeout), prompt caching, guard + input cap. Add per-request tracing and an eval set from real traces | −57% ($0.0155) | Answers unchanged: eval set within the noise floor vs Claude run 2; the guard catches the 8 known abuse requests and no real customer request (the prototype's rules already do) |
| **2. New pipeline, Claude answers** (1–2 months) | Components 1–11; the answer model stays Claude | about −63% variable (direction C ≈ this phase). With fixed costs it beats phase 1 only at high volume: it's paid for by latency and quality, and it's the step that makes phase 3 safe | **Search recall** on logged requests ≥ today's (CZ 68%, EN 89%), measured offline on the new index; "no book" rate and Jaccard within the noise floor; 0 unsold or out-of-stock titles (the validator makes this hold by design); p50 ≤ 5 s, p90 ≤ 10 s; 2 weeks of shadow traffic |
| **3. Answer model → EU model** | Only the answer model: Claude → Mistral Large 4 (and Small 4 as the cheaper comparison) | −88% (B) | Offline on the same pipeline, the same candidates and the same schema: paired bootstrap within the noise floor; grounding (only catalogue ids, titles correct), "already read" and gift constraints respected; red-team suite 100% (prompt leak r061, discount r090, scraper); Czech fluency checked by the LLM judge + a short shop spot-check. Then an **A/B test** on click-through and add-to-cart, with "no book" rate and complaints as guardrails |

**How we'd know, in short:**
- **Before release:** deterministic checks + agreement with Claude, gated on Claude's own variation. This means "not worse than Claude", not "good".
- **After release:** outcomes. Structured output links every recommendation to a book id, so clicks and purchases can be measured.
- **Next step for an absolute quality bar:** a small set labelled by the shop, used to calibrate the LLM judge.

---

## 7. Price guarantee

Today a request costs anywhere from $0.003 to $0.42, so no one can promise a price per request. The design makes cost predictable:
- **Hard caps** (§3) give a known worst case per request: about $0.043 in B, including an escalation and a judged sample. In the prototype:
  - the three pasted logs, which cost $0.30–$0.42 each today, are estimated at $0.006;
  - the most expensive request is a "no match" sent for a second opinion, at $0.014;
  - only 2 of 100 requests (the unverified "no match" answers sent for a second opinion) would cost more than today.
- **Abuse can't spend the budget:** scraping and injection end at the guard; pastes are capped.
- **Spend limits and fallback** live in the gateway, not in each prompt.
- **Self-hosting** (§4) turns variable cost into fixed cost, which is easier to guarantee, but only at high volume.

**What can be guaranteed:**
- a price per handled conversation, above a minimum monthly volume, since the fixed costs need volume;
- plus monitoring that each period's cost/request and quality stay within agreed bounds.

Margin modelling is out of scope; we don't have the shop's volume or margins.

---

## 8. Deployment (bonus)

The design is cloud-agnostic: every component is a container, a managed open-source service, or an API behind the gateway. **Where it runs is the customer's choice.** Anchorlight deploys into the customer's environment, and the customer's data stays there. Two reference stacks:

| | **AWS Frankfurt (eu-central-1): default** | **Scaleway Paris: maximum EU independence** |
|---|---|---|
| When | The customer already runs on AWS (most likely; also the employer's preferred cloud) | The customer wants no US provider in the data path |
| Fixed cost, B | ~$723/month (**rough, not checked**: V26) | €485/month (list prices checked) |
| B vs Claude + phase 1 fixes | from ~56k requests/month | from ~40k requests/month |
| Independence | EU data residency, but a US provider (CLOUD Act). AWS European Sovereign Cloud is an option to check (V28) | EU provider, EU models |

| Layer | AWS | Scaleway | Note |
|---|---|---|---|
| Edge | CloudFront + AWS WAF (rate-based rules, bot control) | CDN + WAF, rate limits | Stops the scraper before any LLM call |
| API service | ECS Fargate (2 tasks), behind an ALB | 2 VMs (PRO2-XXS) | Stateless; FastAPI; autoscaling |
| LLM access | LiteLLM gateway → Mistral models on **Amazon Bedrock** in an EU region if available (V27), else the Mistral API (EU) | LiteLLM → Mistral API (EU) | The gateway hides the provider: switching is configuration |
| Search | Amazon OpenSearch Service (BM25 + k-NN vectors, filters) | Managed OpenSearch | The same index mapping on both |
| Embeddings / rerank | Mistral Embed (Bedrock or API); cross-encoder on EC2 (m7g.xlarge) | Mistral Embed; cross-encoder on a CPU VM | |
| Session store | ElastiCache (Redis / Valkey) | Managed Redis | Expiry; no personal data beyond the session |
| Catalogue sync | EventBridge / Lambda on stock events + a nightly batch to S3 → index | Scheduled job + stock events | Stock in the index, never in the prompt |
| Observability | OpenTelemetry → Langfuse on Fargate, + CloudWatch / X-Ray | Langfuse on a VM + cloud metrics | Cost per request in a dashboard; personal data redacted |
| CI/CD | GitHub Actions → ECR → ECS (or CodePipeline); infrastructure as code (Terraform / CDK) | GitHub Actions → registry → VMs | The eval harness + prototype checks run as gates (§6) |
| Secrets | Secrets Manager | Secret Manager | API keys never in code |
| Self-hosted models (only at high volume) | EC2 GPU instances (g6 / L4 class) with vLLM | L4 / L40S / H100 instances | Behind the same gateway |
| Compliance | GDPR: EU region, data processing agreements, retention limits. AI Act: tell customers they're talking to an AI | same | AI Act classification TO VERIFY |

**What AWS changes, and what it doesn't:**
- **Unchanged:** the pipeline, the models, the variable cost ($0.0043/request), the quality gates.
- **Changed:** the fixed cost is about 1.4× higher (rough), so B needs more volume to beat Claude + phase 1 fixes (~56k vs ~40k requests/month).
- **EU independence becomes partial:** the models stay EU (Mistral), but the infrastructure is a US provider. If independence is a hard requirement, Scaleway or the AWS European Sovereign Cloud (V28).


---

## 9. Risks, limits and next steps

| Risk / limit | Mitigation / next step |
|---|---|
| **Multilingual search recall is not measured**, because the shop's index and an embedding model aren't in the data. The prototype's keyword search reaches 65% CZ / 81% EN with Claude's queries | The first gate of phase 2: offline recall on logged requests before anything goes live |
| Mistral Large 4 / Small 4 have no answers in the data; only Vega's replays show how a mid-size model writes from given candidates | Phase 3 gate on the same pipeline; shadow traffic |
| The Vega replays cover 69 of 89 customer requests (in 20, Vega asked for another search); their Czech result is +15 pp "no book", put down to translated titles | Phase 3 gate on all requests, with book ids, per language |
| Czech writing quality of the EU models is unproven | LLM judge + a short shop spot-check in the phase 3 gate |
| Prompt caching on the EU endpoint isn't confirmed | Baseline is uncached; measure `cached_tokens` on the exact endpoint and model at realistic gaps between requests |
| Search sizing, observability and network costs, latency of search and rerank are estimates | [to_verify.md](to_verify.md); index a representative sample and load-test in phase 2 |
| A wrong "we have nothing" can't be fully caught by rules | Checkable reasons, a second opinion for the rest, the closest books shown anyway (§3a). In the prototype, 1 of 26 wrong "nothing" answers got past all three (in Vega's old loop). The LLM judge samples no-matches too |
| The shop's volume is unknown, and it decides A vs B vs "phase 1 only" | First question to the shop |
| Quality means "not worse than Claude", not "good" | Shop-labelled set + LLM judge; then outcomes from the A/B test |
| The sample is small (89 customer requests, 37 Czech) | Eval set grown from production traces in phase 1 |
| Multi-turn and personalisation are hardly in the data (5 sessions) | Session store in B; profile later, opt-in |
