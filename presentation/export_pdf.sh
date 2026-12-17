#!/usr/bin/env bash
# Regenerate the figures and export the deck to presentation/deck.pdf (one slide per page).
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

deck = Path("presentation/deck.html").resolve()
out = Path("presentation/deck.pdf")
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.goto(deck.as_uri())
    page.wait_for_load_state("networkidle")
    page.pdf(path=str(out), width="1280px", height="720px", print_background=True,
             margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
    browser.close()
print("wrote", out)
EOF
