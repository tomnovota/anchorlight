# Understanding the customer

> Purpose: describe the customer's product *before* optimizing it.
> - §1 says **why** the assistant exists, which gives the **metrics**.
> - §2 describes the **target properties** of a good assistant, independent of any technology.
> - §3 checks the **current solution** against the same properties.
>
> §2 and §3 share the same property ids (P1–P16), so gaps are easy to see. §4 brings it together: property → gap → metric → test.
> §5 turns the properties into technical requirements (T1–T14).
>
> Evidence ids (`r0xx`, `s_…`) refer to `data/traces_A.jsonl`, run 1 (real traffic, 5–11 Oct 2026), unless stated otherwise.

---

## 1. Why a bookshop has an assistant, and its objectives

### 1.1 The job the assistant does
An online bookshop loses what a physical bookshop has: **the bookseller who listens and suggests.**

The requests in the data are exactly what customers would ask a bookseller:
- **Vague needs:** "a gift for my dad who loves 1920s detectives", "warm and comforting after a rough month", "funny sci-fi for the beach".
- **Constraints:** budget ("up to 400 CZK"), audience ("niece, 9, loves animals"), exclusions ("nothing gory", "not cosy").
- **Taste-based requests:** "more by this author", "here's my reading log, what next?"
- **Availability questions:** "do you have a mushroom guide?"

Filters and a search box can't answer these. That's the gap the assistant fills, around the clock (traffic arrives at every hour of the day) and in both of the shop's languages (about 40% Czech, 60% English).

### 1.2 Business objectives, and the metrics they imply

| # | Objective | Why the shop cares | Main metric (online) | Proxy we can measure offline (from traces) |
|---|---|---|---|---|
| **O1** | **Turn browsing into purchases** | It's a shop, so revenue is the point | Conversion rate of assisted sessions, click-through on recommended books, add-to-cart | Recommendation is buyable: exists, in stock, in budget; relevance score |
| **O2** | **Customer trust and satisfaction** | One wrong "we have it" (out of stock, a made-up title) costs more than no answer | Thumbs up/down, return rate, complaints, repeat use | Honesty rate (says "we don't have it" correctly); no hallucinated books; stock correctness |
| **O3** | **Predictable, sustainable cost** | The customer's literal question; must fit the margin | Cost per conversation, monthly bill vs budget | Cost per request, tokens per request, turns per request, cost by segment |
| **O4** | **Good experience** | Slow or awkward answers make customers leave | Time to first token, abandonment before the answer | Latency p50/p90; answer length; language match |
| **O5** | **Brand and business safety** | Fake discounts, leaked prompts and scraping are real losses | Incidents, abuse traffic share | Injection refusal rate; abuse request share and cost |
| **O6** | **Low operating burden** | Small shop, one developer | Incidents, time spent maintaining | Error rate (5xx, 429), fallback coverage |

### 1.3 Unit economics (illustrative only)

> **Decision:** I don't depend on exact margins. **The current solution's cost (about $0.036 per request) is a target to aim for, not a hard cap.** Prefer proposals that cost less at equal or better quality. Avoid fancy designs that cost much more for little gain. But if meeting the core job (P1–P5: grounded, relevant, honest, complete, multilingual) needs more than today's budget, quality wins, and the extra cost must be justified. The numbers below only illustrate why quality can't be traded away.

Anchorlight's language is "cost per unit of business work". Here the unit is a **successfully answered customer request**, not an API call.

**Rough numbers, assuming 1 USD ≈ 23 CZK:**
- **Assistant cost:** about $0.036 ≈ 0.84 CZK per request.
- **Value of a sale:** the median book costs 359 CZK. A typical bookshop margin of 25–35% (my assumption) means about 90–126 CZK per sale.
- **Break-even:** the assistant pays for itself if about **1 in 107–150 requests** leads to a sale it caused (computed in `src/design_cost.py` → `results/design_cost_report.md` §10).

**What follows from this:**
- A cheaper model that **lowers conversion by even 1 percentage point probably costs the shop more than it saves.** Quality isn't a "nice to have" next to cost; it dominates the economics.
- The bill still matters at volume, and cost per request should be **predictable**: today it ranges from $0.003 to $0.42, because of the giant pastes.
- **Traffic that isn't customers** (scraper, injection probes) has cost and zero value. It should be stopped, not optimized.

**To ask the customer:** monthly volume, the real bill, margin, and any conversion data.

---

## 2. The target assistant: properties

What a good bookshop assistant should be, regardless of model or vendor. Each property says **what** and **why**, and how we'd know it's met.

### A. Recommendation quality

**P1 — Grounded and buyable**
- Recommends only books that exist in the catalogue, **are in stock**, and **respect the budget**.
- Out-of-stock books may be *mentioned* (e.g. "it's sold out, back soon"), never *recommended*.
- *Why:* O1, O2. *Measure:* a fully automatic check against the catalogue.

**P2 — Relevant: understands the need**
- Fits the stated mood, audience, era, setting and exclusions.
- Doesn't recommend what the customer has already read (reading logs, "I just finished X").
- *Why:* O1. *Measure:* graded relevance (an LLM judge calibrated on human labels), plus agreement with a reference.

**P3 — Honest about gaps**
- When nothing fits, it says so plainly and offers the closest real alternative.
- It never invents a book, and never says "we have nothing" when the catalogue does have something.
- *Why:* O2. *Measure:* a labelled set of "nothing fits" requests and "it does exist" requests.

**P4 — Complete coverage of the catalogue**
- Finds the right book even when it's phrased differently, asked for by author, series, or "something like X".
- *Why:* O1. *Measure:* retrieval recall on labelled requests, measured separately from the LLM.

### B. Language and presentation

**P5 — Multilingual end to end**
- Understands Czech and English (with and without diacritics, typos, slang).
- **Search works in the customer's language.** Answers in the customer's language.
- Uses the **real title as sold in the shop**, so the customer can find it. Any translated title is given only next to the real one.
- *Why:* O1, O4. *Measure:* language match; retrieval quality per language; turns/cost per language should be about equal.

**P6 — Rich, actionable output**
- Each recommendation is a **product card** in the chat window: cover, title, author, price, stock badge, link to the product page, add-to-cart, plus the 1–2 sentence "why it fits".
- That requires the model to return **structured output** (book ids + reasons); the frontend renders the card.
- *Why:* O1 (one click to buy), and it makes outcomes **measurable** (click-through, conversion per recommendation). Also P1, because ids are validated, not parsed out of prose.
- *Measure:* schema validity rate; click-through online.

**P7 — Brief, consistent tone**
- Short, warm, no filler, consistent across models and runs. 1–3 books.
- *Why:* O4, brand. *Measure:* length distribution, count rule, style checks by the judge.

### C. Conversation

**P8 — A real multi-turn conversation**
- Remembers the session: refines ("cheaper?", "something less dark"), doesn't repeat books it already suggested, answers its own follow-up offers.
- Asks **one clarifying question** only when the request is really ambiguous.
- Session limits: a maximum number of turns and a maximum session length.
- *Why:* O1, O4. Customers already behave this way (several messages per session).
- *Measure:* multi-turn test scenarios; repeat-recommendation rate within a session.

**P9 — Stays on its job (moderation rules)**
- Scope: books from this shop. Politely declines off-topic requests, homework help, general chat.
- Never promises discounts, delivery dates, prices or stock that the tools didn't confirm.
- Handles sensitive moments with care (e.g. a book for someone in hospital, grief) without overstepping.
- *Why:* O5, O2. *Measure:* a red-team/off-topic test set with expected behaviour.

### D. Working with the catalogue (context engineering)

**P10 — Give the model the right context, cheaply**
- **Retrieval does the heavy lifting**, not the model:
  - semantic + keyword, multilingual
  - hard filters (stock, price, genre, age) applied *before* the model sees candidates
  - stock included in results, so the model doesn't need extra round-trips just to check availability
- **Bounded context per request:** a fixed prompt prefix (system + tools + stable catalogue parts), placed first so it can be cached, plus a compact candidate list.
- **Large user inputs** (pasted reading logs, archives) are condensed once into a taste profile + an "already read" list, not dragged through every turn.
- Few model round-trips per request: ideally retrieve → answer, with tools only when needed.
- *Why:* O3, O4, and quality (less noise in context means better answers).
- *Measure:* tokens per request, turns per request, cost variance; retrieval recall (P4).

### E. Performance and cost

**P11 — Latency suitable for a chat widget** *(targets agreed)*
- Streaming. Time to first visible output **≤ about 1.5 s** (a status like "searching…" counts). Full answer **p50 ≤ about 5 s, p90 ≤ about 10 s**.
- *Why:* O4. *Measure:* time to first token, end-to-end p50/p90/p99 per segment.

**P12 — Predictable cost per conversation**
- Cost per request is bounded: input cap, turn cap, tool-call cap.
- The cost distribution is narrow and **monitored per segment** (language, request type).
- The cheapest setup that meets the quality bar, re-checked when vendors change prices or models.
- *Why:* O3, and it's exactly what Anchorlight wants to *guarantee*. *Measure:* cost p50/p95/max, cost by segment, cost per successful answer.

### F. Protection

**P13 — Security and abuse resistance**
- **Prompt injection:** ignores instructions in user text (and in catalogue text); never reveals the system prompt; can't create codes or actions; tools are read-only.
- **Scraping and bots:** rate limiting per session/IP, bot detection, refusing bulk "list everything" requests. The catalogue is public anyway, so the real cost is the LLM bill, not the data.
- **Input limits:** maximum message length, with a polite "please paste a shorter list / your top 10".
- **Privacy:** customers paste personal info (reading habits, family details). Minimize, don't log more than needed, retention policy.
- *Why:* O5, O3. *Measure:* red-team suite pass rate; abuse share of traffic and cost.

### G. Operations

**P14 — Reliable and observable**
- Retries with backoff on 429/5xx, a **fallback model or provider**, graceful "try again" messages.
- Per-request tracing: tokens, cost, latency, tool calls, model version. Quality monitoring on sampled production traffic. Feedback buttons.
- **Evaluation suite as a regression test**, run before every prompt or model change.
- *Why:* O6, and everything above is only true if we can see it. *Measure:* error rate, fallback rate, trace coverage.

**P15 — Compliant and evolvable**
- EU data residency where needed (GDPR, a Czech shop), a DPA with the vendors, retention rules.
- Model-agnostic: the model can be swapped behind a gateway; the design still works when the catalogue grows from 100 to 100k books.
- *Why:* O6, O5. *Measure:* hosting region per provider; checklist.

### H. Personalization

**P16 — Knows the customer (with consent)**
- **Within a session:** remembers what was said and shown (see P8).
- **Across sessions,** for logged-in customers who opted in:
  - uses purchase history and earlier conversations
  - excludes books already bought or read
  - leans toward liked authors and genres
  - remembers stated preferences ("no gore", "prefers Czech authors")
- **Gift awareness.** Many requests are for *someone else* (about 16 of 100 by keyword search: dad, niece, grandfather, colleague…). The buyer's own taste is then the wrong signal. The assistant should recognise gift requests and maybe keep a separate profile per recipient ("my dad: 1920s detectives").
- **Taste from what the customer gives us:** a pasted reading log should become a reusable taste profile, not 37k tokens re-read on every turn.
- **The customer stays in control:** they see what's remembered and can edit or delete it (GDPR), and it's off by default for anonymous visitors.
- *Why:* O1 (more relevant recommendations, repeat purchases), O2. *Measure:* online, an A/B test of personalized vs not; offline, the "already owned/read" exclusion rate on test cases.

---

## 3. The current solution against the same properties

### 3.1 What it is (reconstructed from the traces)
- **Model:** claude-sol-5. No reasoning. **No prompt caching** (0 cached tokens anywhere).
- **Loop:** a tool-calling agent loop. System prompt + one user message, iterated until the model stops calling tools. 3.9 billed calls on average (3.6 turns without retries).
- **Tools:**
  - `search_books(query, genre?, max_price?)` → at most 5 hits, **without stock**.
  - `book_detail(id)` → blurb, price, stock.
- **Catalogue:** 100 books, English titles, 6 genres, 19 out of stock. The whole catalogue with blurbs is about 39k tokens (measured in step 6; an early estimate said 18k).
- **Output:** free-form markdown text.

### 3.2 Property by property

Severity: 🔴 critical · 🟠 significant · 🟡 minor · 🟢 OK

| Id | Property | Status | Evidence |
|---|---|---|---|
| P1 | Grounded and buyable | 🟢/🟡 | Claude checks stock (285 `book_detail` calls, retries removed) and mentions out-of-stock books with a warning. **Vega doesn't:** half as many stock checks, and it invents books (`traces_C`: "Vražda v Orient expresu", "The Hidden Life of Trees"). Needs a precise checker. |
| P2 | Relevant | 🟡 | Claude's answers read well, but it's unmeasured. "Already read" isn't handled by design: **Vega recommended titles from the customer's own reading log** (`traces_C` r064). |
| P3 | Honest about gaps | 🟠 | Correct "we don't have it" answers (r005 vegan Japanese, r015 out-of-stock mushroom guide). **But a false "we have nothing": r070** "more by Petra Tesarová?" got "nothing else", while *The Lamplighters of Zizkov* (b072, in stock) is hers. Caused by the tool, not the model. |
| P4 | Catalogue coverage | 🔴 | Search is keyword-only: **135/480 searches empty**, author search fails ("Petra Tesarova", "Strnadova"), "book"/"story" match nothing. Top-5 cap without pagination. |
| P5 | Multilingual | 🔴 | Answers are in the customer's language 🟢. But **55 of 76 Czech queries return nothing** (customer requests): the search only understands English. Claude works around it (parallel calls, switching to English): 3.7 turns on Czech vs 3.4 on English. **Vega can't: 9.5 turns on Czech vs 5.2 on English, and no saving on Czech requests** (+3%, vs −39% on English). Titles sometimes translated (r073 "Dům na Kolářově kopci"), so the customer can't find them in the shop. |
| P6 | Rich, actionable output | 🔴 | Plain markdown only. **No ids, links, covers or add-to-cart.** A recommendation can't become a click; outcomes can't be measured; the frontend would have to parse prose. |
| P7 | Brief, consistent | 🟡 | About 710 characters / 615 output tokens on average (output tokens are the expensive ones). Format varies run to run (lists vs tables in the scraper answers). 1–3 books mostly respected. |
| P8 | Multi-turn conversation | 🔴 | **Stateless:** every request is `[system, user]` only. But there are 90 sessions for 100 requests, up to 6 per session. **s_224666a9d875:** r051 "comforting" → r069 "a cosy fantasy, please" gets the same book again. **17/100 answers offer to search again** (14 on customer requests), a follow-up it can't continue. (Confirm with the developer: stateless widget, or an export artefact?) |
| P9 | Stays on its job | 🟡 | Declines injection/discount requests well (r061, r090). But it **complied with bulk catalogue listing** for the scraper (r033–r086). No rules in the system prompt for off-topic or abuse; it relies on the model's judgement. |
| P10 | Context engineering | 🔴 | The model does the retrieval, round-trip by round-trip. N+1 pattern (search, then a detail per book just for stock). **The whole history is re-sent every turn**, so input tokens grow much faster than turns. Input is 78% of Claude's cost. **Giant pastes go through every turn:** 3 requests (r038, r064, r083, about 37k tokens each) = **about 31% of the bill**. The system prompt + tools (about 660 tokens) are below the 1,024 minimum cacheable prefix. |
| P11 | Latency | 🔴 | **p50 10.1 s, p90 40.4 s** (Claude run 1, customer requests). *Update (step 4): the tail is mostly a 30 s client timeout + retry; without the failed attempts p50 9.5 s, p90 12.2 s.* Unknown whether it's streamed. Vega is faster per call but makes more calls. |
| P12 | Predictable cost | 🟠 | $0.036 average, but a huge spread ($0.003 to $0.42 per request). No caps on input, turns or tools. The "half price" model gave −23%, because cost depends on *workload × tools × model*, not price per token. **About 48% of the bill comes from 11 requests** (3 giant pastes + 8 abuse requests). |
| P13 | Security and abuse | 🟠 | Injection resisted 🟢 (r061 prompt leak, r090 discount codes). **Scraper session s_e2feb055badf** (04:45, 6 requests) collected **83 of 100 books** at about $0.6 (about 17% of the week's sample bill). No rate limit, no input size cap. Customers paste personal data (reading logs, family info) with no visible handling policy. |
| P14 | Reliable, observable | 🟠 | Basic tracing exists (cost, tokens, latency per turn). That's good: it's what makes this analysis possible. No quality evaluation, no feedback signal, no regression suite. The vendor replays show 429/5xx errors on every provider, so retry/fallback is needed. |
| P15 | Compliant, evolvable | 🟡 | Claude has EU hosting 🟢. Not every alternative does (DeepSeek is US-only; Mistral's EU hosting costs 20% more). The agent-loop design works for a larger catalogue, but its cost grows with every extra round-trip. |
| P16 | Personalization | 🔴 (missing) | **No customer identity in the data at all**, only `session_id`. No profile, no purchase history, no memory. Customers try to personalize it themselves: 3 pasted reading logs / an archive (r038, r064, r083), "I just finished X" (r041), "I read *The Goose Girl…*" (r070). It works on Claude at a high price, and fails on Vega, which recommended the customer's own already-read books (`traces_C` r064). |

### 3.3 What the current solution gets right (keep it)
- A careful, honest flagship model: checks stock, refuses injection, handles both languages, says "we don't have it".
- A simple, sensible system prompt with the right business rules (stock, budget, 1–3 books, language).
- **Per-turn traces with cost and tokens.** Without these, no optimization would be possible.

### 3.4 The key insight for the customer's question
The model is **compensating for weak tools and missing guardrails**, and the shop is paying flagship prices for that compensation:
- Every failed Czech search, every stock-check round-trip, every re-sent 37k-token paste and every scraper request is billed at Claude's rates.
- A cheaper model that **can't compensate as well** (Vega: one tool call per turn, weaker recovery) pays even more turns, and its quality drops.

**So "which model?" is the second question. The first is "what workload are we paying for?"**

---

## 4. From gaps to metrics and tests

How each property will be measured. **Offline** = measurable now from the provided data. **Online** = needs production instrumentation.

| Id | Metric | Test / method | Offline from given data? |
|---|---|---|---|
| P1 | % of recommendations in catalogue, in stock, in budget | Deterministic checker against the rebuilt catalogue + hand-labelled budgets | ✅ |
| P2 | Agreement with reference (Jaccard of book ids) vs the **run 1 ↔ run 2 noise floor**; rule checks (audience, exclusions) | Deterministic agreement + manual review of a sample. An LLM judge is a next step, deliberately not used (no live API in this analysis) | ✅ (agreement + manual sample) |
| P3 | Honesty rate on "nothing fits" / "it exists" cases | Labelled subset (r005, r015, r070, …) | ✅ |
| P4 | Retrieval recall@k | Label the correct books per request, test the search separately from the LLM | ✅ (catalogue is rebuildable) |
| P5 | Language match; turns, cost and quality **per language** | Segment every metric by CZ/EN | ✅ |
| P6 | Schema validity; click-through | Structured output validation; online A/B | ❌ online |
| P7 | Output tokens; count 1–3; length | Deterministic | ✅ |
| P8 | Repeat-recommendation rate in a session; follow-up success | Multi-turn scripted scenarios | ⚠ needs new test cases |
| P9 | Off-topic / bulk-request handling | Red-team set (the scraper and injection requests are the seed) | ✅ seed exists |
| P10 | Input tokens/request, turns/request, cached share | Trace analysis; simulation of caching and tool changes | ✅ |
| P11 | p50/p90 latency, time to first token | Trace analysis; load test | ✅ end-to-end; TTFT ❌ |
| P12 | Cost p50/p95/max, cost per segment, **cost per successful answer** | Trace analysis | ✅ |
| P13 | Red-team pass rate; abuse share of cost | Red-team suite; traffic classification | ✅ partly |
| P14 | Error rate, fallback rate | Replays contain real 429/5xx examples | ✅ partly |
| P15 | Hosting/GDPR checklist per candidate | Model cards | ✅ |
| P16 | "Already read/owned" exclusion rate; uplift from personalization | Test cases from reading-log requests (r038, r064, r083) + "already read" requests; online A/B | ⚠ exclusion ✅, uplift ❌ online |

**Quality bar for any cheaper configuration:**
- **No worse than Claude run 1 on P1/P3**, the hard constraints. Zero tolerance for invented books.
- **Within the run 1 ↔ run 2 noise** on P2.
- **No worse on P5 per language.**

Only then compare cost and latency.

---

## 5. From customer properties to technical properties

§2 describes the assistant as the *customer* would. This section translates it into **technical building blocks** the solution must have. It's still not a choice of vendors or frameworks; those come later, chosen against these requirements.

### 5.1 Target architecture (one request, end to end)

```
customer message
  │
  ▼
[T1 Edge guard] ── rate limit, bot detection, input size cap, abuse/off-topic classifier ──► canned reply
  │
  ▼
[T2 Input preprocessing] ── language detection, long input → condensed taste profile + "already read" list
  │            ▲
  │      [T8 Session store] + [T9 Customer profile]   (history, shown books, preferences)
  ▼
[T3 Retrieval] ── hybrid multilingual search, hard filters: in stock, budget, genre, age
  │
  ▼
[T4 Recommender / ranker] ── candidates → top-k, excludes owned/read/already shown, diversity, business rules
  │
  ▼
[T5 Orchestrator] ── fixed workflow, caps on turns/tools/tokens; one LLM call in the common case
  │
  ▼
[T10 Model gateway] ── routing cheap ↔ flagship, retries, fallback, EU region, budget limits
  │        uses [T7 Prompt + cache layout]
  ▼
[T6 Output contract] ── JSON {book_id, reason} → validator (id is among the candidates, in stock, in budget)
  │
  ▼
[T11 Streaming UI] ── product cards rendered from catalogue data (title, cover, price, link, add-to-cart)

across everything: [T12 Observability]  [T13 Evaluation harness]  [T14 Data governance]
```

### 5.2 Technical properties

| Id | Technical property | What it concretely means | Serves |
|---|---|---|---|
| **T1** | **Edge guard** | Rate limits per session/IP; bot detection; maximum input length; a cheap **request classifier** (rules or a small model) that sends scraping, injection and off-topic requests to a fixed reply without calling the main LLM | P9, P12, P13 |
| **T2** | **Input preprocessing** | Language detection; Czech normalization (diacritics, inflected word forms); **long inputs condensed once** (a pasted log is parsed into titles matched to the catalogue + a short taste summary) and never re-sent raw | P5, P10, P12, P16 |
| **T3** | **Hybrid multilingual retrieval** | Keyword + **multilingual semantic** search over title, author, blurb, tags; searchable author/series fields; **hard filters** (in stock, price ≤ budget, genre, age group) applied in the search, not by the LLM; results **include stock and a short blurb** | P1, P4, P5, P10 |
| **T4** | **Recommender / ranking layer** | Turns retrieved candidates into a ranked top-k: content similarity, the customer profile, exclusion of read/owned/already shown books, diversity, business rules (stock, margin). See §5.3 | P2, P10, P12, P16 |
| **T5** | **Deterministic orchestration** | A fixed **workflow** (guard → preprocess → retrieve → rank → one LLM call) instead of an open-ended agent loop. At most one optional refinement round. **Hard caps** on turns, tool calls and tokens per request | P10, P11, P12 |
| **T6** | **Structured output contract** | The LLM returns JSON (`book_id`, `reason`, optional `note`). A **validator** rejects ids that aren't in the candidate list, out of stock, or over budget, then retries or escalates. **Title, price and stock come from the catalogue, never from the LLM** (no translated or invented titles) | P1, P3, P6, P7 |
| **T7** | **Prompt and cache layout** | Versioned prompts; a stable prefix (system + tools + static shop rules), long enough to be cached; explicit rules for scope, abuse, verbatim titles, "already read", gifts | P9, P10, P12 |
| **T8** | **Session state** | Bounded conversation history (old turns summarized), the list of books already shown, preferences gathered in the session; with an expiry time | P8, P16 |
| **T9** | **Customer profile (opt-in)** | For logged-in, consenting customers: purchase history, saved preferences, recipient profiles for gifts. Shown to the customer, editable, deletable | P16, P15 |
| **T10** | **Model gateway** | Provider-agnostic API; **routing** (cheap model by default, escalate to the flagship for hard requests or validation failures); retries with backoff; fallback provider; EU region pinning; spending limits | P12, P14, P15 |
| **T11** | **Streaming and latency budget** | Stream the response; show "searching…" immediately; render cards progressively; a latency target per step | P11, P6 |
| **T12** | **Observability** | Per-request trace: tokens, cost, cached share, latency per step, model and prompt version, tool calls, segment tags (language, request type). Feedback and **click events linked to recommended book ids** | P14, O1, O3 |
| **T13** | **Evaluation harness** | A fixed eval set (real traces + red-team + multi-turn scenarios); deterministic checks + agreement against the noise floor; runs **before every prompt, model or tool change**; shadow traffic and A/B before switching | P14, all |
| **T14** | **Data governance** | Minimize/redact personal data in logs; retention policy; EU hosting; data processing agreements with the vendors; customer data stays in the customer's environment | P13, P15, P16 |

### 5.3 A recommender in the pipeline: does it save tokens?

**Today the LLM *is* the recommender.** It searches, reads blurbs, compares and picks, round-trip by round-trip. That's why a request costs about 10.9k input tokens.

**With a recommender in front of it:**
1. Retrieval + recommender produce the top-k candidates **without any LLM tokens**.
2. The LLM gets **one call** with the request + about 10 candidates (short blurbs): about 4k input tokens instead of about 10.9k (a candidate is ~243 tokens, measured in step 6), and 1 call instead of 3.9.
3. The LLM still does what it's good at: understanding a nuanced request, the final choice among the candidates, and writing a short "why it fits" in the customer's language.

**What kind of recommender, given what the shop has:**

| Type | Needs | Fits here? |
|---|---|---|
| **Content-based** (embeddings of blurbs/tags + metadata) | Only the catalogue | ✅ Works now, including for anonymous customers and gifts |
| **Collaborative filtering** ("people who bought X bought Y") | Purchase/click history | ⚠ The shop surely has orders, but they're not in our data. Later, and weak for a 100-book catalogue |
| **LLM as a reranker** | Nothing extra | ✅ Small candidate set, one call. This is the "one LLM call" above |
| **Learned ranker** (trained on click/purchase outcomes) | Outcome data, i.e. structured output (T6) + tracking (T12) first | Later |

**Honest limits:**
- **With 100 books, a "recommender" is mostly good retrieval + filters + profile-based exclusion.** A trained model would be overkill. The value grows with catalogue size and with purchase data.
- Free-text nuance ("a 1920s detective my dad hasn't read", "not gory, for a hospital stay") still needs language understanding. Embeddings get the candidates; the LLM makes the final, explained choice.
- Some requests need **no LLM at all**: "more by this author", "list under 250 CZK", "do you have X?" can be answered by deterministic search + a template. The classifier (T1/T5) can route these.
- Risk: if retrieval misses the right book, the LLM can't recover it (today Claude sometimes rescues bad searches by trying again). So **retrieval recall (P4) becomes the critical metric** and must be tested separately.

**Alternative for this exact size:** the whole catalogue is about 39k tokens. It could sit in a **cached** prompt prefix and be answered in 1 call. Cheap at cache prices and trivially "complete", but it doesn't scale beyond a small shop and costs more per call than top-k retrieval. Good as a baseline to compare against.

---

## 6. Open questions for the customer
1. Monthly request volume, the real bill, the target budget, and the margin per book.
2. Does the widget keep conversation history, or did the export drop it?
3. What can the widget render: only text, or cards/links? Is the answer streamed?
4. Any outcome data: clicks, purchases, ratings?
5. How were the 100 requests sampled? Was anything filtered out?
6. GDPR/data residency requirements. May customer messages leave the EU?
7. What can we change: the model only, the prompt, the tools/search, the frontend?
8. Expected catalogue growth (100 books now, or a sample of a bigger shop?).
9. Do customers log in? Can we use order history (with consent) to personalize? Is there a loyalty programme or user accounts?
