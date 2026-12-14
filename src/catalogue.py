"""Rebuild the shop's catalogue from the tool outputs in all full traces.

search_books gives id, title, author, genre, price.
book_detail gives id, title, author, blurb, price, in_stock.
We merge both and check that every source agrees on every field.

Run:  python3 src/catalogue.py   ->  results/catalogue.json
"""
import json
from collections import defaultdict

from load import RESULTS, load_traces_a, load_traces_c, tool_results


def sources():
    a = load_traces_a()
    yield "claude_run1", a["1"].values()
    yield "claude_run2", a["2"].values()
    yield "vega", load_traces_c().values()


def rebuild():
    # field -> book_id -> {value: set of sources}
    seen = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for src, traces in sources():
        for tr in traces:
            for name, _args, result in tool_results(tr):
                books = result if name == "search_books" else [result]
                for b in books:
                    if not isinstance(b, dict) or "id" not in b:
                        continue
                    for field, value in b.items():
                        if field != "id":
                            seen[b["id"]][field][json.dumps(value, ensure_ascii=False)].add(src)

    catalogue, conflicts = {}, []
    for book_id in sorted(seen):
        book = {"id": book_id}
        for field, values in seen[book_id].items():
            if len(values) > 1:
                conflicts.append({"id": book_id, "field": field,
                                  "values": {v: sorted(s) for v, s in values.items()}})
            book[field] = json.loads(next(iter(values)))
        catalogue[book_id] = book
    return catalogue, conflicts


def main():
    catalogue, conflicts = rebuild()
    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "catalogue.json", "w", encoding="utf-8") as f:
        json.dump(list(catalogue.values()), f, ensure_ascii=False, indent=1)

    books = list(catalogue.values())
    missing_detail = [b["id"] for b in books if "in_stock" not in b]
    genres = defaultdict(int)
    for b in books:
        genres[b.get("genre", "?")] += 1
    prices = sorted(b["price"] for b in books)
    print(f"books: {len(books)}  (ids {books[0]['id']}..{books[-1]['id']})")
    print(f"field conflicts between sources: {len(conflicts)}")
    for c in conflicts:
        print("  ", c)
    print(f"no book_detail seen (stock unknown): {missing_detail}")
    print(f"out of stock: {sum(1 for b in books if b.get('in_stock') is False)}")
    print(f"no genre seen: {[b['id'] for b in books if 'genre' not in b]}")
    print(f"genres: {dict(genres)}")
    print(f"price CZK: min {prices[0]}, median {prices[len(prices)//2]}, max {prices[-1]}")


if __name__ == "__main__":
    main()
