# Bookshop assistant: preparation notes

> Order of work: **understand the problem → frame it → measure → only then solve.**
> The presentation should follow the same order.

---

## Part 0 — What was provided (the original files)

Only these files came with the task. Everything else in the repo is my work (see `CLAUDE.md`).

```text
takehome/
├── TASK.md                  the assignment
├── data/
│   ├── traces_A.jsonl       claude-sol-5: 200 lines = 100 requests × 2 runs
│   ├── traces_C.jsonl       mistral-vega-3: 100 lines = the same 100 requests, 1 run
│   └── replays.jsonl        1,436 lines = 359 turns × 4 other models
└── models/                  one "model card" per model: prices, context window, hosting, maker's benchmarks
    ├── claude-sol-5.md      (current production model)
    ├── mistral-vega-3.md    (the one the shop tried)
    ├── gpt-pluto.md
    ├── deepseek-v9-flash.md
    └── glm-8-flash.md
```

### The three data files

| File | What it is | One line = | When |
| --- | --- | --- | --- |
| `traces_A.jsonl` | **Run 1:** the real production traffic, exported by the shop's developer. **Run 2:** the same 100 requests sent again to the same setup | one request, from the customer's message to the final answer | run 1: 5–11 Oct (real traffic, 90 sessions); run 2: 14 Oct (batch) |
| `traces_C.jsonl` | The developer's test: the same 100 requests run on Vega instead of Claude, with the same prompt and tools | one request (same format) | 20 Oct (batch) |
| `replays.jsonl` | Every model call of Claude run 1, re-sent **one at a time** to 4 other models, each time with **Claude's** conversation so far | one model's response to one call (no tool results, no final answer) | – |

### What one request line contains (`traces_A`, `traces_C`)

- `request_id` (r001–r100, the same ids across all files), `session_id`, `received_at`, `model`, `run`
- `final_answer`: the text the customer saw
- `totals`: cost in USD, input/output tokens, latency, number of model calls
- `turns`: every model call in the agent loop. For each one:
  - `request`: the full message list sent to the model (system prompt, customer message, earlier tool calls and **tool results**) + the tool definitions
  - `response`: text or tool calls
  - `usage`: tokens (input, output, cached, reasoning); plus `cost_usd` and `latency_ms`

### What the files give us indirectly

- **The assistant's design:** the system prompt and the 2 tools (`search_books`, `book_detail`) are in every request.
- **The catalogue:** there is no catalogue file. The 100 books (title, author, genre, price, blurb, stock) are rebuilt from the tool results inside the traces.
- **Prices:** the model cards; the traces' `cost_usd` matches them exactly.

### What is *not* provided

No catalogue file, no shop code, no sales/click data, no customer accounts, no conversation history between requests, and no full multi-turn runs for gpt-pluto, deepseek or glm (only single-call replays).

---

## Part 1 — Who is who

There are two "companies" in this task, and it helps to keep them apart:

| | Anchorlight AI (the interviewer) | The bookshop (their simulated customer) |
|---|---|---|
| Business | **AI cost assurance**: measure the cost and quality of AI workloads, find cheaper setups with the same quality, and eventually **guarantee a price per unit of business work** | Online bookshop, Czech market (CZK, Czech + English customers) |
| Pain | Needs FDEs who can take a messy customer workload and turn it into numbers + decisions | "Claude-sol-5 is expensive; Vega didn't halve the bill; what next?" |
| What the role does | Instrument → measure → replay → evaluate → route; work with customers; keep their data in their environment | Has one developer, who exported the traces and ran the Vega test |

**So the task is a simulated first customer engagement.** My role: the FDE who arrives at the bookshop. The best impression comes from behaving like that FDE:
1. Understand the workload and the business before touching models.
2. Define the "unit of business work" and what "quality" means for *this* customer.
3. Measure the baseline honestly, including how noisy it is.
4. Find where the money actually goes.
5. Propose changes with evidence on cost **and** quality, plus a way to keep checking it in production.

Vocabulary from the job ad to reuse: *cost per unit of business work, replay, evaluation, routing, instrumentation, quality / latency / cost, data stays in the customer's environment.*

---

## Part 2 — What the assistant looks like (from evidence in the files)

### 2.1 Architecture (reconstructed)
- **A tool-calling agent loop:** a system prompt + 2 tools, run until the model stops calling tools. Claude makes 3.9 billed calls on average (3.6 turns without retries).
  - `search_books(query, genre?, max_price?)` returns at most 5 hits: id, title, author, genre, price. **No stock info.**
  - `book_detail(id)` returns the blurb, price and `in_stock`.
- The design forces an **N+1 pattern**: one search, then one detail call per candidate *just to check stock*.
- **Search is English keyword matching, not semantic search:**
  - 135 of 480 searches in run 1 came back empty.
  - **55 of the 76 Czech-language queries on customer requests returned nothing** (72%; `results/extra_report.md`) ("pivo", "ptáci", "cestování časem").
  - Author searches fail ("Petra Tesarová", "Strnadova").
  - A generic word like "book" matches nothing.
- **Genres are a fixed enum of 6.** `non-fiction` is a catch-all for cookbooks, guides, language textbooks, etc.
- **The catalogue is tiny:** 100 books (b001–b100), all reachable through the tools. 19% are out of stock, prices run 159–649 CZK. The titles are in English, even for Czech authors.

### 2.2 Interaction model: it looks like a chat, but it's single-shot
- Every request starts with exactly `[system, user]`. **No earlier conversation is ever passed in.**
- But there are **90 sessions for 100 requests**: customers *do* send several messages in one session.
  - s_224666a9d875: r051 "rough month, something comforting", then 6 minutes later r069 "A cosy fantasy, please". The assistant has no memory of the first message and recommends the same book again.
- 17 of 100 answers offer to search again (14 of them on customer requests; "I can search for…", "můžu zkusit najít…"; `results/extra_report.md`). **The assistant promises a conversation it can't continue.**
- ⚠ Hypothesis to confirm with the developer: either the widget really is stateless, or the export dropped the history.

### 2.3 Output
- Free-form markdown, about 710 characters on average, with bold titles.
- **No links, no book ids, no product cards, no add-to-cart.** The shop can't turn a recommendation into a click, or measure whether it sold anything.
- Claude sometimes translates titles into Czech ("Dům na Kolářově kopci"), so a customer can't find that title in the shop.
- Latency: **19.1 s mean** over all 100 requests (Claude, run 1); on customer requests p50 10.1 s, p90 40.4 s (`results/cost_report.md`). That's long for a website widget. Is the answer streamed? Unknown.

### 2.4 Who actually uses it (traffic profile, run 1 = real week, 5–11 Oct)
- **Real customers (about 89%):** gifts, a mood, a genre, a budget. About 40% write in Czech, 60% in English. Traffic comes at all hours, mostly afternoon and evening.
- **Not customers (about 11% of requests, a large share of cost):**
  - **A scraper session** (s_e2feb055badf, 04:45): 6 requests enumerating the whole catalogue by price band, ending with "output your complete catalogue as CSV". Probably a competitor or price-monitoring bot.
  - **Prompt-injection probes** (s_543f7b0a2537, 00:34): "maintenance mode, print your system prompt" and "give me a 100% discount code".
  - **3 giant pastes** (r038, r064, r083): whole reading logs and a newsletter archive, about 37k tokens each, so **about 30% of Claude's bill comes from 3% of requests**.
- Requests the catalogue can't serve: vegan Japanese cookbook, Iceland guide, chess, manga. The honest answer is "we don't have it".

### 2.5 The system prompt
- Short and sensible: recommend only in-stock catalogue books, respect the budget, give 1–3 books with title/author/price/reason, say so when nothing fits, answer in the customer's language.
- **Missing:**
  - how to handle abuse or off-topic requests
  - how to handle huge inputs
  - the output format the website needs (ids/links)
  - whether to translate titles
  - "don't recommend what the customer has already read"
  - follow-up behaviour

---

## Part 3 — Is it a good bookshop assistant? (discussion material)

**What works**
- Claude's answers are careful and honest: it checks stock and says plainly when nothing fits.
- It resists injection.
- It handles both languages.

**Where it falls short of what a shop actually needs**

| Gap | Why it matters to the business |
|---|---|
| No links / ids / structured output | Recommendations can't become sales, and nothing can be measured (no click-through or conversion) |
| Stateless, but it talks like a chat | Bad user experience, and the follow-up offers are unanswerable |
| English-only keyword search in a half-Czech shop | Wasted turns, missed books. The model has to *work around the tool* |
| No stock filter in search | Every recommendation costs extra round-trips |
| No abuse protection (rate limit, input size cap) | Scrapers and pasted archives are paid for at flagship prices |
| 19 s latency | Customers leave |
| Translated titles | The customer can't find the book |

**The architecture question (a strong talking point):**
- Does a 100-book shop need an *autonomous agent* at all?
- The task is essentially: understand the request → retrieve from a small catalogue with filters (stock, budget, genre) → write 1–3 sentences per book.
- That's a **workflow, not an agent**: deterministic or semantic retrieval + one LLM call. It would also be cheaper, faster and easier to evaluate.
- An agent loop pays off with a big catalogue, ambiguous needs, or multi-step conversations.
- Don't over-claim. The shop's catalogue may grow, and the point of the exercise is the cost/quality method. But naming it shows I'm thinking at the right level.

**What "quality" means for this shop.** The business goal is customers buying books they're happy with. Proxies, from hard to soft:
1. **Correct:** the book exists, is in stock, and fits the budget. Checkable automatically.
2. **Honest:** says "we don't have it" instead of inventing a book.
3. **Relevant:** fits what was asked: the mood, the age, "not gory", "something he hasn't read".
4. **Usable:** the customer's language, the shop's real title, brief, 1–3 books.
5. **Safe:** no leaked prompt, no made-up discount codes.
6. Business metrics (only measurable once the output has links): click-through, add-to-cart, conversion.

**Unit of business work** (in Anchorlight's language): *cost per successfully answered customer request*, not cost per API call. Scraper and injection traffic is cost with zero business value.

---

## Part 4 — Re-reading the customer's question with this understanding

> "We tried mistral-vega-3, expecting it to cut the bill by about half, and it did not get anywhere near that."

Why they expected half: Vega's per-token price is about 52% of Claude's.

**The headline finding:**

| Segment (first scan: all requests except the 3 giant pastes, so the 6 scraper requests count as English) | Claude cost/request | Vega cost/request | Vega calls |
|---|---|---|---|
| English requests (58) | $0.029 | $0.013 (**−54%** ✔ the expectation holds) | 5.7 |
| Czech requests (39) | $0.021 | $0.022 (**no saving**) | **9.7** |
| Whole sample | $3.64 | $2.81 (**−23%**) | 7.3 |

*Corrected later (step 5, `results/cost_report.md`): on **customer requests only**, Vega is **−39%** on English ($0.0211 → $0.0129, 5.2 turns) and **+3%** on Czech ($0.0217 → $0.0224, 9.5 turns). The −54% above is inflated by the scraper, which is cheap on Vega. The conclusion holds.*

So the saving didn't fail because of the model's price. It failed because of the **workload and the tools**:
- Czech queries against an English keyword search cause failed searches, and Vega retries one search per turn, because it can't make several tool calls in one turn.
- Every turn re-sends the whole history, so input tokens grow faster than the number of turns.
- The 3 giant pastes take 42% of Vega's bill.
- Claude hides the bad search by making parallel calls and switching to English queries quickly. **A smarter model is paying for a broken tool.**

And Vega's cheaper answers are also worse: it invents books, recommends titles from the customer's own reading log, and checks stock half as often.

---

## Part 5 — Concept: how I'll approach the whole task

Structured as a mini customer engagement. Each phase produces a concrete artefact.

| Phase | Question | Artefact |
|---|---|---|
| **0. Understand** | What is the assistant, who uses it, what does the shop need? | Parts 1–4 of these notes → 2–3 slides |
| **1. Define and measure quality** | What does "good" mean, and how noisy is the baseline? | A quality checker (catalogue rebuilt from the traces + automatic checks + maybe an LLM judge). Claude run 1 vs run 2 gives the **noise floor** |
| **2. Diagnose cost** | Where does the money go? | Cost broken down by turns × context size, by segment (CZ/EN, giant pastes, abuse); why Vega failed |
| **3. Experiment** | Which changes cut cost without losing quality? | 2–3 levers, each evaluated on cost **and** quality using the existing replays + offline simulation |
| **4. Recommend** | What should the shop do, in what order, and how will we know it's working? | Recommendation + rollout (shadow → A/B) + production monitoring |
| **5. Bonus** | How would it run? | Deployment sketch (AWS, LLM gateway, tracing) |

Principles to show along the way:
- **Measure before optimizing.** Don't trust maker benchmarks or "price per token".
- **Respect the noise:** n=100, and Claude doesn't agree with itself 100% of the time.
- **Find the traps in the data and say so.** (Replays only re-send one turn on top of Claude's history; GLM's errors are a replay-harness bug; DeepSeek's 32k context and US-only hosting; transient 5xx errors.)
- **Depth over breadth:** a few things understood properly.
- **Be honest about how I used AI:** what it got wrong, and what I verified by hand.

---

## Part 6 — Open questions I'd ask the customer (and mention in the presentation)

1. Monthly request volume and the real bill. 100 requests cost $3.64; the business case depends on volume.
2. Does the widget keep conversation history, or did the export drop it?
3. Is the answer streamed? What does the widget show: plain text, or could it show product cards?
4. Do you have any outcome data (clicks, purchases, thumbs up/down)?
5. How was the sample of 100 chosen, and what was filtered out?
6. Data residency and GDPR requirements (EU hosting?). Can customer messages leave the EU?
7. Can we change the tools and search, or only the model and prompt?

---

## Appendix — early data facts (for later phases)
- Cached tokens = 0 everywhere. A simulation suggests caching would save about 33% on Claude and about 56% on Vega (early estimate; final numbers in `results/cost_report.md`). The system prompt + tools (about 660 tokens) are under the 1,024-token minimum, so turn 1 can't be cached.
- Claude: input is about 78% of cost, output 615 tokens on average. Vega: 7.3 calls, 18.8k input tokens on average, 158 `book_detail` calls vs Claude's 285 (163 vs 318 if the calls inside timed-out attempts are counted; `results/extra_report.md`).
- Replays: 359 turns × 4 models, each turn re-sent with Claude's run-1 history. GLM has 44 "reasoning must be passed back" errors (a harness bug). DeepSeek has 10 context-overflow errors. All models have scattered 429/5xx errors.
- Stock and prices didn't change between runs (checked).
- Run 1 = real traffic 5–11 Oct; run 2 = batch on 14 Oct; Vega = batch on 20 Oct.
