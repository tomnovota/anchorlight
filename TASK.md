# Exercise: the bookshop assistant

**Problem:** An online bookshop has an assistant on its website that
recommends books from the shop's catalogue to customers.

> We run claude-sol-5 and it costs a lot. We tried mistral-vega-3,
> expecting it to cut the bill by about half, and it did not get anywhere
> near that. What could we do next?

The shop cares about the quality of what the assistant recommends, not only
about the bill.

**Goal:**

- Try some approaches, produce some code and some results, then come and show
  us and have a chat about it: how you think, why you chose what you chose,
  its limits, what you would do with more time, and whether the results make
  sense.
- What you suggest has to hold up on quality as well as on cost: tell us how
  you would know.
- Pick a few things and understand them properly. We will ask about them in
  depth. We do not expect an e2e solution.

**Philosophy:** The journey and the next steps matter more than the result.
Expect an evening or two. Use any tools you like, AI assistants included: that
is expected and encouraged, and we are interested in how you work with AI.
What you present is yours, and you must understand it. It is not a contest in finding the best black-box tool, so your own simple
solution beats a blind one.

**Data:**

- `data/traces_A.jsonl`: the shop's assistant on claude-sol-5: a sample from one
  week in October, exported by the shop's developer (run 1), and the same 100
  requests sent to it again a week later (run 2), so you can see how much its
  answers vary on their own.
- `data/traces_C.jsonl`: the developer's run of the same sample on mistral-vega-3.
- `data/replays.jsonl`: every turn of run 1 sent again to four other models
  (gpt-pluto, mistral-vega-3, deepseek-v9-flash, glm-8-flash).
- `models/`: the model cards.
- The model names are pseudonyms: they point to a real vendor family, but the
  models do not exist under these names. The prices, context windows and other
  facts on the cards, and how each model behaves in the data, are set for this
  task and do not describe any real model.

**Presentation:** About 75 minutes, in Czech, in any form you like (slides,
walking through code, drawing, ...). The day before, send us whatever you
will present from and any code you wrote.

**BONUS:** Choose a stack, ideally on a cloud, and say how you would deploy and
run the recommended solution. You do not have to build it.
