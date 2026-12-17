# Presentation brainstorm (draft v1)

## Principles

- **Main idea: a real customer engagement, not a homework task.**
  - No decision relies on the data being small: the catalogue is assumed to be about 500k books, not 100. We count fixed infrastructure and the break-even volume, a price guarantee, EU data residency, abuse traffic and a gated rollout.
  - Example to say out loud: "putting the whole 100-book catalogue in the prompt would work here, and I rejected it, because a real shop has hundreds of thousands of books."
- **Decisions the client should have made are marked where they happen** (💬: "I'd discuss this with the client → what I decided"). Only where such a decision really exists, not on every slide. All of them are collected in one table (§C), which can be a backup slide and a README section.
- **Examples from the data** wherever they help (r036, r061, r064, the scraper, r070…): one real request beats an average.
- **Slides:** English, brief, mostly tables and figures, about 20 main slides plus backups. **We speak Czech.**
- **The repo is the evidence.** Every slide has a footer `→ file` pointing to where the full story and the numbers are. The README follows the same sections as the slides.
- **Depth:** each section covers *everything briefly*; topics that go deeper link (◆ Dn · slide N) to an appendix slide D1–D6. A "deep-dive menu" slide at the end lets the interviewers choose.
- **Client questions:** an orange table at the bottom of a slide, only where a decision really needed the client: question · why ask · what I decided. The full list (Q1–Q16) is the backup slide.

## A. Timeline (75 min)

| # | Section | Min | Slides |
|---|---|---|---|
| 0 | Agenda · results in brief · workflow and AI · limits of the setup | 7 | 4 |
| 1 | Initial scan: what I received, first impressions | 3 | 1 |
| 2 | Understanding the customer (before the data) | 6 | 3 |
| 3 | What's wrong today: all 16 problems, the shop's Vega test, what the shop's data lacks | 7 | 3 |
| 4 | Data preparation, the 10 traps | 4 | 2 |
| 5 | Evaluation: the 6 experiments, a worked metric example, results, levers | 12 | 7 |
| 6 | Proposal: design, alternatives, rollout, price guarantee, prototype demo, deployment | 12 | 9 |
| 7 | Limits · what next · deep-dive menu | 2 | 2 |
| | **Discussion / deep dives** | **22** | appendix D1–D17 + backup Q1–Q16 |

About 50 min of talk; the interviewers can interrupt at any time.

---

## B. Slide by slide

### 0a. Agenda

- The table above, simplified, ending with "we can change it".

### 0b. Results in one slide (a teaser)

| | Measured | Modelled |
|---|---|---|
| Why Vega didn't halve the bill | the design (an open search loop + English-only search), not the model | |
| Quick fixes on Claude, answers unchanged | **−57%** [−69, −37] | |
| Recommended EU pipeline (B) | | **−88%**, p50 10 s → ~2 s, worst case capped |
| How we'd know quality holds | Claude vs Claude = the noise floor; gates per phase | |

### 0c. How I worked

- **Figure:** a timeline of the steps with planned vs actual hours (`solution_steps.md`: ~12 h in total).
- **Tool:** Claude Code in VS Code, only.
- **How I worked with it** (the working practices):
  - **Project rules in `CLAUDE.md`:** no live API calls, no hand labels, every number comes from code that can be re-run, never modify `data/`.
  - **Results in structured files, not in the chat:** each phase writes its outcome to a file (understanding, shortcomings, design, reports in `results/`), so the work doesn't depend on the conversation.
  - **Logs:** a session log (`ai_sessions.md`, 2–3 bullets per session) and a step log with planned vs actual time (`solution_steps.md`).
  - **Suggestions first, then steering, then the build:** for each phase I asked for options, chose and steered, and only then let it produce the solution.
  - **Regular checks of correctness:** I asked it to test and verify; flagged cases were checked by hand; `run_all.sh` regenerates everything; consistency passes over the numbers; a final review against the raw data.
  - **Open items are explicit:** `to_verify.md` lists everything not derived from the data, and I checked the prices myself.
- **Confidentiality:** no NDA, so I used a general AI tool. With a real client I would:
  - get the client's approval first;
  - use an enterprise or zero-retention setup, or models in the client's cloud account (e.g. Bedrock);
  - redact personal data in the traces;
  - use local models if required.
- → `ai_sessions.md`, `CLAUDE.md`, `solution_steps.md`

### 1. Initial scan of the files

- **Why scan first:** to know what the data can and can't answer before planning anything.
- **How:** read the task, the model cards, a few raw traces and the job ad, with AI summarising and me checking.
- **Table, what we got:** the 3 files, what each one is, and the catch in each:
  - Claude run 2 is a re-send, which makes it a noise floor;
  - the replays are single turns on Claude's history;
  - the glm errors are a harness bug.
- **First numbers:**
  - Vega makes 7.3 calls per request vs Claude's 3.9;
  - caching is used nowhere;
  - 3 pastes cost about 30% of the bill.
- 💬 how the sample was chosen · whether the widget keeps history or the export dropped it
- → `notes.md`

### 2. Understanding the customer, before any analysis

- **Why:** to decide what a good assistant is *independently* of the data and of what the developer already tried, so earlier mistakes don't bias the solution.
- **Slide 2.1: objectives O1–O6 → metrics** (one table).
- **Slide 2.2: the target properties P1–P16** grouped A–H, with the current solution as traffic lights (🔴🟡🟢) next to them.
- **Slide 2.3: the key reframing.** "Which model?" is the second question; the first is "what work are we paying for?" Plus a sketch of the target architecture made *before* the data analysis.
- 💬 volume and margin · outcome data (clicks, purchases) · latency targets · what we're allowed to change (model only, or prompt, search and frontend) · GDPR and data residency
- → `understand_customer.md`

### 3. What's wrong today

- **Slide 3.1: the current assistant.** S1–S16 condensed into about 6 rows with evidence and impact:
  - search: English only; author search fails;
  - design: an open loop that re-sends its history;
  - cost: no caching, billed retries, no input cap;
  - abuse: the scraper takes 17% of the bill; prompt-leak risk;
  - output: free text, no ids, so clicks can't be measured;
  - operations: no quality evaluation.
- **Slide 3.2: the shop's Vega test.** What was wrong with the *experiment*:
  - it changed the model inside an unsuitable design;
  - it measured only the bill;
  - it had no quality check and no error bars;
  - its result, −23% [−44%, +3%], isn't reliably cheaper, and Czech broke (59% "no book").
- 💬 "Before swapping models, let's agree on how we measure quality." That conversation should have happened before their test.
- → `shortcomings.md` §1, `cost_report.md`, `bootstrap_report.md`

### 4. Data preparation

- **Slide 4.1: what I built and why.** A pipeline figure: traces → catalogue rebuilt from tool outputs (100 books, 0 conflicts) → book mentions parsed from free text → automatic checks.
- **Slide 4.2: data traps and gaps,** each with my decision:
  - **traps:** billed retries counted as turns; off-policy replays; the glm bug; unknown stock for 3 books; hidden metadata in the shop's search;
  - **gaps:** no labels; no outcome data; small n (37 Czech requests).
- 💬 a catalogue export (instead of rebuilding it) · a few labelled examples of good recommendations · outcome data · API access to run new experiments
  - **Decision:** no live API, no hand labels; quality = automatic checks + Claude as the reference.
- → `src/catalogue.py`, `src/mentions.py`, `shortcomings.md` §2

### 5. Evaluation and experiments

- **Slide 5.1: how to measure quality without labels** 🔎. Claude run 1 is the reference and run 2 is the noise floor; bootstrap gives the error bars.
  - **Figure:** "no book" rate and Jaccard per model, with the noise-floor band, CZ vs EN.
- **Slide 5.2: where the money goes.** **Figure:** the bill by traffic slice (customer EN/CZ, pastes, scraper), plus input = 78% of the bill.
- **Slide 5.3: why Vega didn't halve the bill** 🔎. Calls per request, then the r036 trace as a story (Czech query → `[]` ×3 → "we have nothing" / Agatha Christie). Search recall: the query writer decides (Claude 68% vs Vega 11% on Czech).
- **Slide 5.4: levers, each simulated with its quality next to it.**
  - **Figure:** a waterfall from $0.0364: −8% (retries) → −36% (+ caching) → −57% (+ guard) → workflow.
  - **Or a scatter:** cost vs quality gap, with the noise-floor band.
- **Slide 5.5: what else the checks found:**
  - gpt-pluto recommends out-of-stock books (18);
  - Vega leaks its system prompt (r061);
  - Claude lists 83 books to the scraper;
  - Vega translates titles.
- 💬 which failures matter most to the business (a wrong "we have nothing" vs an out-of-stock book) · whether to block scrapers
- → `quality_report.md`, `cost_report.md`, `retrieval_report.md`, `extra_report.md`, `bootstrap_report.md`

### 6. The proposal

- **Slide 6.1: the answer** = the measured vs modelled table (design.md §1). "−57% is the number to promise, −88% is the target."
- **Slide 6.2: the architecture** (a diagram, 7 steps + 4 side components). One line per component on *why* it's there, with its evidence id.
- **Slide 6.3: the three directions A / B / C** (one table: cost, worst case, latency, EU independence, shortcomings), plus the break-even by volume.
- **Slide 6.4: the prototype as evidence, with a live demo.**
  - **Proposal:** introduce it as "the deterministic parts already run on the 100 real requests".
  - **Show:** the guard catches all 8 abuse requests and no customer; the validator rejects Vega's invented books.
  - **Demo:** `python3 src/prototype.py --show r036 --answers vega_replay`.
  - Ends with the "no match" problem 🔎: what the prototype revealed, and the policy that fixes it.
- **Slide 6.5: rollout and how we'd know.** Three phases, one change each, each with a gate on the noise floor; then the A/B test on clicks.
- **Slide 6.6: deployment.**
  - **Proposal:** one slide, the AWS (default) vs Scaleway table, plus the layer list as a backup.
  - **Framing:** "deployed in the client's environment".
  - Price guarantee: hard caps give a known worst case per request.
- 💬 volume (decides A vs B vs "phase 1 only") · cloud and residency · whether the frontend can show product cards · budget for a pilot
- → `design.md`, `prototype.md`, `design_cost_report.md`, `to_verify.md`

### 7. Limits, what next, deep-dive menu

- **Top 4 limits:**
  - multilingual search recall isn't measured;
  - Large 4 has no answers in the data;
  - quality means "not worse than Claude", not "good";
  - small n.
- **Next steps:** the first 2 weeks with the client (the questions + phase 1).
- **Deep-dive menu** (the interviewers pick):
  - 🔎1 quality without labels;
  - 🔎2 why Vega failed;
  - 🔎3 the "no match" problem;
  - 🔎4 the cost model, break-even and price guarantee;
  - 🔎5 search recall;
  - 🔎6 working with AI.

---

## C. Questions for the client → my decision (one backup slide + a README section)

| # | I'd ask / discuss | Why it matters | What I decided without an answer |
|---|---|---|---|
| Q1 | Monthly volume, the real bill, the budget, the margin per sale | It decides A vs B vs "phase 1 only" (break-even ~40k requests/month) | Today's $0.036 per request is an aim, not a cap; break-even shown for 10k / 100k / 1M |
| Q2 | How the 100 requests were sampled; was anything filtered? | Representativeness, error bars | Treated as representative; bootstrap intervals everywhere |
| Q3 | Does the widget keep history, or did the export drop it? | Multi-turn design | Stateless (every request is `[system, user]`); a session store in B |
| Q4 | What can we change: model, prompt, search, frontend? | The solution space | Everything; phase 1 needs only configuration changes |
| Q5 | Catalogue size and growth | Prompt vs search design | About 500k titles; no whole catalogue in the prompt |
| Q6 | What is a good recommendation? A small labelled set? | An absolute quality bar | No hand labels; Claude as the reference + noise floor; labelled set + LLM judge as a next step |
| Q7 | Outcome data (clicks, purchases, ratings) | Measuring business value | None exist; structured output (book ids) makes them measurable; A/B test in phase 3 |
| Q8 | Latency expectations; streaming; can the frontend show cards? | P11, the UI | My targets: first output ≤ 1.5 s, p50 ≤ 5 s, p90 ≤ 10 s; cards assumed possible |
| Q9 | GDPR, data residency, EU independence | Model and cloud choice | EU models and hosting preferred |
| Q10 | Cloud and the existing environment | Deployment, fixed cost | AWS Frankfurt by default, Scaleway for maximum EU independence |
| Q11 | API access and a budget for new model runs | Testing Large 4 / Small 4 | Offline only; new runs are the phase 3 gate |
| Q12 | Policy on scrapers and bulk listing; prompt-leak sensitivity | Guard rules | Block bulk listing, rate-limit, refuse injections |
| Q13 | Customer accounts, order history, consent | Personalisation | Not in B; an opt-in profile later |
| Q14 | Does the shop sell Czech editions? Must titles be verbatim? | Translated titles | Titles always come from the catalogue (ids), never written by the LLM |
| Q15 | How do you judge answer quality today? What must not get worse? | Their Vega test had no quality measure | No change is judged on cost alone; every cost number has its quality next to it |
| Q16 | May your traces go to an AI tool, and in which setup? | Confidentiality of customer messages | No NDA here, so a general AI tool; with a client: approval first, zero retention or models in their own cloud, personal data redacted |

## D. Figures to make (from `results/`, generated by code)

1. Cost waterfall: today → the phase 1 levers → B (measured vs modelled shown differently, e.g. solid vs hatched).
2. The bill by traffic slice, Claude vs Vega (stacked bars).
3. Quality vs the noise floor: "no book" rate per source, CZ / EN, with the band.
4. Calls per request and search hits, Claude vs Vega (Czech).
5. The architecture diagram.
6. The work timeline (planned vs actual hours).

## E. Decided

- Figures: generated by Python in the repo, so they can be re-run.
- Slides: an HTML deck in the repo.
- Use examples from the data generously.
- Feedback round 1 (step 7): client questions as a "question · why ask · decided" table at the bottom of the slide (Q15, Q16 added); slide index in the top corner; all 16 problems on one slide; the data gaps (M1–M10) moved to section 3, traps (D1–D10) stay in section 4; new slides "six offline experiments" and "how the metrics are computed (r048)"; deep-dive tags now link to real appendix slides D1–D6; 0c states no API calls (with a client, experiments are new API runs).
- Exhaustive deck (user preference: all information in the deck, skip live): appendix D8–D17 added from notes.md Part 2, cost_report §1, understand_customer.md §5.2–5.3, extra_report, design.md §3, §5, §9, prototype.md, to_verify.md; catalogue facts now computed in `src/extra_checks.py`.
- Feedback round 2 (step 7): rows I talk about are dark, the rest grey (S, D, M tables); unit-economics card on the objectives slide (`design_cost_report.md` §10); a price-guarantee slide with `figures/price_guarantee.svg`; appendix D7 "why not the cheapest models" (also in `design.md` §4); latency table in D4; OPTIONAL tags on the data-gaps, traps and deployment slides; label headlines rewritten as claims; Czech speaker notes (section F).

## F. Speaker notes (CZ)

2–3 věty na slide, na co nezapomenout. Slidy jsou podle nadpisu (čísla se mohou posunout). **Kontrolní časy** (kumulativně): konec 0 → 7 min · 1 → 10 · 2 → 16 · 3 → 23 · 4 → 27 · 5 → 39 · 6 → 51 · 7 → 53. Když jsem pozadu, přeskočím slidy OPTIONAL a u tabulek mluvím jen o tmavých řádcích.

### 0 · Úvod (7 min)
- **Titulní slide.** Zadání jsem bral jako skutečnou zakázku pro klienta, ne jako cvičení na 100 požadavcích. Všechno, co uvidíte, je v repozitáři a každé číslo spočítá kód (`run_all.sh`).
- **Agenda.** Asi 53 minut prezentace, zbytek diskuse a hloubkové ponory podle vás. Oranžové tabulky dole jsou místa, kde bych se normálně zeptal klienta; ◆ odkazuje na slide v příloze.
- **Výsledky ve zkratce.** Drahý není model, ale návrh: LLM dělá vyhledávač v otevřené smyčce nad vyhledáváním, které umí jen anglicky. Vega proto ušetřila jen −23 %, a to ještě v rámci náhody, a na češtině kvalita spadla. Rychlé opravy dají −57 % beze změny odpovědí — to bych slíbil; −88 % je cíl, ke kterému se dojde přes brány kvality.
- **Jak jsem pracoval.** Asi 12 hodin, Claude Code ve VS Code. Pravidla pro AI v `CLAUDE.md`, výsledky do souborů, ne do chatu, logy sezení, nejdřív návrhy, pak moje směrování, pak stavba; pravidelné kontroly správnosti. Žádná API volání — u klienta by experimenty byly nové běhy přes API. Bez NDA bylo možné použít běžný AI nástroj; u klienta nejdřív souhlas a zero-retention nebo modely v jeho cloudu.
- **Limity zadání.** Hlavní pravidlo: žádné rozhodnutí nesmí záviset na tom, že je úloha malá, offline a bez klienta. Proto katalog počítám na ~500k titulů, ke každému srovnání dávám chybové úsečky a každé číslo má štítek změřeno / simulováno / modelováno.

### 1 · Co jsem dostal (3 min)
- **Soubory a první dojmy.** Nejcennější „dárek“ v datech: Claude odpověděl na stejných 100 požadavků dvakrát — to je šumová hladina pro kvalitu. Pasti: retry po timeoutu se účtují, replaye nejsou plné běhy, Vega je za US ceny. Hned na začátku: Vega dělá 7,3 volání na požadavek proti 3,9 u Clauda a 3 vložené čtenářské deníky dělají 31 % účtu.

### 2 · Pochopení zákazníka (6 min)
- **K čemu asistent je.** Než jsem se podíval na řešení, definoval jsem cíle obchodu — nezávisle na datech, aby mě chyby vývojáře nesvedly. Karta s jednotkovou ekonomikou: ztráta 1 procentního bodu konverze stojí víc než celý asistent. Proto kvalita má přednost před cenou.
- **16 vlastností.** Ke každé vlastnosti metrika a test; dnešní asistent je kritický v 7 ze 16. Co zachovat: pečlivý model, rozumný prompt a hlavně trasy s cenou a tokeny, bez nich by analýza nešla.
- **Přerámování.** Otázka „který model“ je až druhá; první je, za jakou práci obchod platí. Model dnes kompenzuje slabé nástroje — každé prázdné české hledání, každé ověření skladu, každý znovu poslaný deník. Cílový tvar jsem nakreslil dřív, než jsem cokoli měřil.

### 3 · Co je dnes špatně (7 min)
- **16 problémů.** Mluvím jen o tmavých: české dotazy nic nenajdou (72 %), smyčka posílá celou historii (vstup = 78 % účtu), chybí limit vstupu (deníky 31 %) a volný text bez ID knih. Zbytek je v `shortcomings.md`.
- **Test s Vegou.** Vyměnili model uvnitř stejné smyčky a měřili jen účet. −23 % je v rámci náhody a na češtině Vega v 59 % řekla „nic nemáme“, i když Claude knihu našel. Správný závěr: návrh nedovolí žádnému modelu být levný.
- **Data, která obchod drží (OPTIONAL).** Co chybělo mně, chybí i obchodu: štítky, výsledky (kliky, nákupy), export katalogu. V návrhu to řeší trasování a eval set ve fázi 1, ID knih ve fázi 2, A/B test ve fázi 3.

### 4 · Příprava dat (4 min)
- **Katalog a štítky.** Katalog jsem složil z výsledků nástrojů — 100 knih, 0 konfliktů. Ručně jsem neoznačoval: co je dobré doporučení, je rozhodnutí obchodu, a otázka je relativní — „levněji a ne hůř“.
- **Deset pastí (OPTIONAL).** Tři hlavní: retry vypadají jako další tahy, replaye jako plné běhy, a vyhledávání obchodu má skrytá metadata, takže moje BM25 je jen dolní mez.

### 5 · Evaluace a experimenty (12 min)
- **Šest experimentů.** Každý odpovídá na jednu otázku, všechny jsou offline nad zaznamenanými voláními. X1 je šumová hladina, proti ní měřím všechno ostatní.
- **Šumová hladina.** Claude se sám se sebou shodne na 98 % požadavků, Jaccard 0,82. Kandidát je „v pořádku“, pokud jeho rozdíl proti běhu 1 není větší než rozdíl běhu 2. Dokazuje to „ne hůř než Claude“, ne „dobře“.
- **Výpočet na r048.** Babička a zahrada: Claude běh 2 sdílí 2 ze 3 knih, Jaccard 0,67. Vega po 13 tazích řekne „nic nemáme“; v replayi knihu najde, ale přeloží název do češtiny, takže neodpovídá katalogu. Pak průměr po jazycích, rozdíl proti běhu 2 a bootstrap.
- **r036.** Stejný požadavek: Claude zkusí česky, nic, přepne do angličtiny a za 3 tahy má knihy. Vega zkouší 12× česky, nic, a nakonec doporučí Agathu Christie, kterou obchod neprodává. Graf: tohle platí systematicky.
- **Odkud je mezera.** Když Vega dostane Claudovy výsledky hledání, je angličtina v šumové hladině; čeština +15 bodů — a všech 5 případů jsou přeložené názvy správných knih. Problém je smyčka a hledání, ne psaní odpovědi. Pozor: replaye pokrývají jen 69 z 89 požadavků.
- **Páky.** Každá páka má vedle ceny kvalitu. Poslední řádek je past: Vega + opravy vychází −77 %, ale čeština je pořád rozbitá. Bez sloupce kvality by vypadal jako vítěz. Levnější modely: D7.
- **Co dalšího kontroly našly.** Vega vypíše systémový prompt (r061) — výměna modelu je bezpečnostní změna. Scraper: 83 knih a 17 % účtu. Opakování v rámci sezení: asistent nemá paměť.

### 6 · Návrh (12 min)
- **Odpověď podle jistoty.** Měřeno → simulováno → modelováno. Slibuji −57 %, cíl −88 %. Neznámé, dokud neprojdou branami: vícejazyčná úspěšnost hledání a odpovědi Mistral Large 4.
- **Architektura B.** LLM dělá jednu práci: vybere 1–3 z 10 kandidátů a řekne proč, jako JSON s ID. Guard, hledání, řazení a validátor jsou obyčejný kód. Pod každým krokem je „proč“ z dat.
- **Tři směry.** Stejná pipeline, jiné přepínače. B je výchozí; A pro velmi nízkou marži, C tam, kde je špatná odpověď drahá.
- **Bod zvratu.** Pod ~40k požadavků měsíčně je nejlevnější samotná fáze 1. Pak B ospravedlňuje latence, čeština, měřitelné kliky a nezávislost na USA, ne cena. Objem je první otázka, kterou bych klientovi položil.
- **Prototyp (demo).** `python3 src/prototype.py --show r036 --answers vega_replay`. Guard zachytí 8 z 8 zneužití a žádného zákazníka. Pravidla jsem psal nad stejnými požadavky, takže produkce potřebuje odložený red-team set. Když demo selže, ukážu výstup na slidu.
- **„Nic nemáme“.** Validátor odmítne špatnou knihu, ale ne špatné „nic“, a skóre hledání je neoddělí. Proto: zdůvodnění s ověřitelnými ID, jinak druhý názor, a vždy 3 nejbližší knihy.
- **Rollout.** Jedna změna na fázi, každá za bránou. Kdyby se kvalita pohnula, víme proč — na rozdíl od testu obchodu.
- **Cenová garance.** Dnes stojí požadavek $0,003 až $0,42 bez stropu. B má tvrdé limity, takže nejhorší případ je ~$0,043; to je základ garance ceny za konverzaci nad minimálním objemem. To je přesně Anchorlight.
- **Nasazení (OPTIONAL).** AWS Frankfurt jako výchozí, Scaleway pro plnou nezávislost. Pipeline a brány jsou stejné, mění se jen fixní náklady a míra nezávislosti.

### 7 · Závěr (2 min)
- **Limity.** Vícejazyčná úspěšnost hledání neměřena, Large 4 nemá v datech odpovědi, kvalita = „ne hůř než Claude“, malý vzorek. První dva týdny: otázky na klienta, nasadit fázi 1, eval set z provozu.
- **Menu.** Kam chcete jít hlouběji? D1–D7, kód naživo nebo cokoli z repozitáře.
