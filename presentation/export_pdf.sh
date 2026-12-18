#!/usr/bin/env bash
# Regenerate the figures and export both decks to PDF (one slide per page):
#   deck.html -> deck.pdf (main: workflow and reasoning, 61 slides in 10 sections),
#   deck_short.html -> deck_short.pdf (short, 19 slides + 1 backup), deck_long.html -> deck_long.pdf (long, with appendix)
#
# First time only:
#   uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
#   .venv/bin/playwright install chromium
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

"$PY" src/figures.py
"$PY" - <<'EOF'
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    for name in ["deck", "deck_short", "deck_long"]:
        deck = Path(f"presentation/{name}.html").resolve()
        out = Path(f"presentation/{name}.pdf")
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(deck.as_uri())
        page.wait_for_load_state("networkidle")
        page.pdf(path=str(out), width="1280px", height="720px", print_background=True,
                 margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        page.close()
        print("wrote", out)
    browser.close()
EOF
