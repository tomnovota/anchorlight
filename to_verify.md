# To verify

Everything in [design.md](design.md) that is **not** derived from the data in this repo. Each item says what to check, where it's used, and how much the conclusion depends on it. The values sit as constants at the top of [src/design_cost.py](src/design_cost.py): change one there and re-run (`./run_all.sh`).

## 1. Prices (high impact)

**Status:** ✅ checked · 🟡 partly checked, something still open · ⬜ not checked yet. Prices were checked by the user in Dec 2026 (Mistral pricing page, Scaleway Paris list prices).

| # | Assumption | Value used | Status / finding | Impact if wrong |
|---|---|---|---|---|
| V1 | Small EU model prices per 1M tokens | Understanding + A's answer: **Mistral Small 4** $0.15 / $0.60; guard: **Ministral 3 3B** $0.10 / $0.10; both +10% EU | ✅ list prices checked. Alternative: Ministral 3 8B $0.15 / $0.15 (cheaper output, weaker) | A's cost ($0.0011/request); small in B/C |
| V2 | EU embedding model per 1M tokens | Mistral Embed $0.10 +10% EU | 🟡 price checked; **confirm Embed is available on an EU regional endpoint** | Small (query ≈ 0; catalogue one-off ≈ $13) |
| V3 | B's answer model | **Mistral Large 4**: $0.70 in / $0.07 cached / $2.10 out, +10% EU (replaces the Vega card price) | 🟡 price checked. **Still open: does Large 4 (or the cheaper Small 4) pass the eval?** Hold retrieval constant: the same candidates, rules and schema for Vega, Large 4 and Small 4; compare Czech fluency, grounding (only supplied books, titles exact), "already read" and gift constraints; record tokens and latency | B = $0.0043 (−88%) with Large 4; $0.0018 (−95%) if Small 4 passes; $0.0066 (−82%) at the Vega card price |
| V4 | Prompt caching of the 1,500-token prefix on the answer model | **Not counted** (B's baseline is uncached) | 🟡 Documented for Large 4 (cache blocks of 64 tokens); no cached rate listed for Small 4. **Check live** on the exact EU endpoint and model id: same `prompt_cache_key` and identical rules first, vary only the customer text and candidates; read `usage.prompt_tokens_details.cached_tokens` at realistic gaps between requests | A full hit saves ~$0.001 per answer ($1 per 1,000): B −88% → −91% |
| V5 | Infrastructure per month (Scaleway Paris, 730 h, before tax) | OpenSearch node 4 vCPU / 16 GB + 100 GB **€154.47**; 2 × PRO2-XXS app VMs **€81.90**; Redis RED1-MICRO **€35.04** (3 nodes €74.46); reranker PRO2-XS **€81.90** | ✅ list prices checked. ⬜ Scaleway announced **price changes from 1 Jan 2027**: refresh for the launch month | Sets the break-even volumes (B vs phase 1: ~40k requests/month) |
| V5a | Search sizing (16 GB RAM, 100 GB disk) is enough for 500k books with vectors | assumption | ⬜ Index a representative sample with the real vectors, text fields and filters; measure disk, memory and latency | Bigger node = higher fixed cost |
| V5b | Observability (self-hosted Langfuse) | €81.90 (one PRO2-XS VM) | ⬜ Not priced: depends on ingestion and retention | ±€50–100/month |
| V5c | VM disks, load balancer, backups, network | €50/month | ⬜ allowance only | ±€50/month |
| V5d | A second search node = high availability | +€154.47 (direction C) | ⬜ A hardware cost, not a verified HA topology | C's fixed cost |
| V5e | Exchange rate | 1.10 USD/EUR | ⬜ check the rate at the time of the offer | All fixed costs in USD |
| V6 | One inference GPU on an EU cloud (Scaleway Paris, on demand) | L4 24 GB €575, L40S 48 GB €1,073, H100 PCIe 80 GB €2,093 per month | ✅ prices checked. ⬜ **Whether one GPU can serve the chosen model** at peak concurrency and p95 latency: rent the smallest plausible GPU briefly with the exact checkpoint, quantisation and serving settings. If it needs two, price two | Self-hosting break-even: ~157k (L4) to ~573k (H100) requests/month per GPU |

## 2. Model quality and behaviour (high impact, needs new model runs)

| # | Assumption | How to verify |
|---|---|---|
| V7 | The EU model writes good Czech (the card says "not stated") | Run the eval set; LLM judge for fluency; 20–30 answers spot-checked by a Czech speaker at the shop |
| V8 | A small EU model can do the understanding step (filters, CZ + EN keywords, "already read", gifts) reliably as JSON | Run it on the 89 customer requests; compare its keywords' search recall with Claude's queries (`src/retrieval.py`) |
| V9 | A small model can classify abuse (scraper, injection, off-topic) with no false positives on real customers | The prototype's *rules* already catch all 8 abuse requests with 0 false positives, but they were written on the same data. Test the classifier on a held-out red-team set; false-positive rate on real customer traffic |
| V10 | Escalation to the flagship for about 5% of requests (unverified "no match" answers + validator failures) | Measured on recorded answers in the prototype: Claude 2%, Vega replay 9% (6 of 7 are translated titles that JSON ids remove). Measure in shadow traffic with the real JSON contract, incl. how often the reason codes `not_sold` / `over_budget` can be checked against the index |
| V11 | A second search round is needed for 20–30% of requests | Recall after round 1 on the new index (today: 68% for Czech with Claude's queries) |
| V12 | Multilingual hybrid search reaches at least today's recall (CZ 68%, EN 89%) | Build the index on the real catalogue; measure on logged requests. **The main risk of the design** |
| V13 | The EU model resists prompt leaking behind the guard (Vega printed its prompt on r061) | Red-team suite in CI |

## 3. Latency (medium impact)

| # | Assumption | Value used | How to verify |
|---|---|---|---|
| V14 | Embedding + hybrid search with filters, p50 | 0.15 s | Load test on the 500k-book index |
| V15 | Cross-encoder rerank of 50 candidates on CPU, p50 | 0.2 s | Benchmark the chosen model |
| V16 | Mistral Large 4 / Small 4 answer as fast as Vega's replays (1.1 s), and Small 4 plans as fast as Vega's turn 1 (0.7 s) | proxy | Measure in the V3 runs; the replay calls carried long histories, so probably faster |
| V17 | First output ≤ 1.5 s by streaming a status line | design | Needs the shop's frontend to support streaming (missing data M8) |

## 4. Design sizes (low–medium impact)

| # | Assumption | Value used | Note |
|---|---|---|---|
| V18 | Rules prompt (cacheable prefix) | 1,500 tokens | Today's prompt + tools ≈ 676 tokens; the new rules add abuse, verbatim titles, gifts, JSON format |
| V19 | Candidates in the answer call | A 20, B 10, C 15 | Fewer = cheaper; too few = recall risk. Each costs ~243 tokens (measured) |
| V20 | Input cap for pasted reading logs | 2,000 tokens | Check that a condensed log still keeps the "already read" titles |
| V21 | Catalogue size | 500k titles | Ask the shop; it affects only the one-off embedding and the index size |
| V22 | LLM judge share | B 2%, C 10% | A monitoring choice, not a requirement |

## 5. Facts outside the data

| # | Claim | Check |
|---|---|---|
| V23 | Qdrant (Berlin), Langfuse (Berlin), Mistral (Paris) and Scaleway (Paris) are EU companies; LiteLLM, vLLM, OpenSearch and Valkey are open source | Company and licence pages |
| V24 | AI Act: a shop recommendation chatbot is limited-risk, with a transparency duty (tell users it's an AI) | AI Act Art. 50 and the risk categories; ideally legal advice |
| V25 | The chosen EU cloud offers managed Kubernetes / serverless containers, managed Redis, a CDN/WAF and GPUs in an EU region | Provider product pages |

## 5b. AWS (the employer's preferred cloud; not checked yet)

| # | Assumption | Value used | How to verify |
|---|---|---|---|
| V26 | AWS Frankfurt (eu-central-1) on-demand prices for B: OpenSearch r6g.large.search + 100 GB gp3 ~$160; ECS Fargate 2 × (2 vCPU / 8 GB) ~$196; ElastiCache t4g.small ~$27 (3 nodes ~$80); EC2 m7g.xlarge for the reranker ~$140; Langfuse on Fargate ~$100; ALB, NAT, WAF, transfer ~$100 | ~$723/month for B (my rough estimates) | AWS Pricing Calculator for eu-central-1. Consider Savings Plans / reserved instances. **Decides B vs phase 1 on AWS (~56k requests/month)** |
| V27 | Mistral Large 4, Small 4, Ministral 3 3B and Mistral Embed are on **Amazon Bedrock in an EU region**, at prices close to Mistral's own API | calculator uses Mistral API prices | Bedrock model catalogue and pricing for eu-central-1 / eu-west-3. If not available, call the Mistral API from AWS via the gateway (data then leaves AWS for Mistral's EU endpoint) |
| V28 | AWS European Sovereign Cloud is available and offers the needed services (OpenSearch, Fargate, ElastiCache, Bedrock) | option only | AWS announcements and service list; price difference vs eu-central-1 |

## 6. Questions for the shop (decide the direction)

1. **Monthly request volume.** It decides "phase 1 only" vs B (break-even ~40k requests/month on Scaleway, ~56k on AWS).
2. **Which cloud the shop runs on** (AWS or other), and whether EU independence is a hard requirement.
3. **What the shop pays today for hosting the assistant and its search.** If B replaces some of it, the break-even drops.
4. Catalogue size and how often stock changes.
5. Can the frontend show product cards and stream output?
6. Do customers log in? Is there consented order history (for later personalisation)?
7. Margin per order, and what a bad recommendation costs. This decides B vs C.
