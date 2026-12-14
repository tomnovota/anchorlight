"""Find which catalogue books a final answer mentions.

Method (deliberately simple, deterministic):
- normalise text: lowercase, strip diacritics, collapse punctuation;
- a book is *mentioned* if its full catalogue title appears in the answer;
- every **bold** span that matches no catalogue title is reported as *unmatched*
  (a translated title, an invented book, or just emphasis): these need a human look.

It does NOT decide "recommended" vs "only mentioned" (e.g. "I left out X, it's
out of stock"). That distinction is left to hand labels.

Run:  python3 src/mentions.py   ->  results/mentions.jsonl + summary
"""
import json
import re
import unicodedata

from load import RESULTS, load_traces_a, load_traces_c


def norm(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9']+", " ", text)
    return f" {text.strip()} "


def load_catalogue():
    with open(RESULTS / "catalogue.json", encoding="utf-8") as f:
        return json.load(f)


def find_mentions(answer, catalogue):
    a = norm(answer or "")
    ids = [b["id"] for b in catalogue if norm(b["title"]) in a]
    titles = [norm(b["title"]) for b in catalogue]
    unmatched = []
    for span in re.findall(r"\*\*(.+?)\*\*", answer or ""):
        s = norm(span)
        if len(s.split()) < 2:  # skip single-word emphasis
            continue
        if not any(t in s or s in t for t in titles):
            unmatched.append(span.strip())
    return ids, unmatched


def main():
    catalogue = load_catalogue()
    a = load_traces_a()
    runs = {"claude_run1": a["1"], "claude_run2": a["2"], "vega": load_traces_c()}
    rows = []
    for run, traces in runs.items():
        for rid in sorted(traces):
            ids, unmatched = find_mentions(traces[rid]["final_answer"], catalogue)
            rows.append({"run": run, "request_id": rid, "mentioned_ids": ids, "unmatched_bold": unmatched})

    with open(RESULTS / "mentions.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    for run in runs:
        rs = [r for r in rows if r["run"] == run]
        n_ids = [len(r["mentioned_ids"]) for r in rs]
        print(f"{run:12s} answers with 0 mentioned books: {sum(n == 0 for n in n_ids):3d}  "
              f"mean mentioned: {sum(n_ids)/len(n_ids):.2f}  "
              f"answers with unmatched bold spans: {sum(bool(r['unmatched_bold']) for r in rs)}")
    print("\nunmatched bold spans (need a human look):")
    for r in rows:
        if r["unmatched_bold"]:
            print(f"  {r['run']:12s} {r['request_id']}  {r['unmatched_bold']}")


if __name__ == "__main__":
    main()
