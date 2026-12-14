"""
help_search.py — ручной FTS-поиск по help.db.

Использование:  py cli/help_search.py "заказ поставщику"
Не читает tasks/. Один аргумент = один запрос. FTS-санитизация в kb_core.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import kb_core

QUERIES_PATH = ROOT / "queries" / "queries.sql"
MAX_SNIPPET = 160


def _clip(s, n=MAX_SNIPPET):
    if not s:
        return ""
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def run(query, limit=10):
    queries = kb_core.load_queries(QUERIES_PATH)
    rows = kb_core.run_query(queries, "help_search", {"query": query})
    return rows[:limit]


def render(query, rows):
    out = [f"# help_search: {query}", f"_results: {len(rows)}_", ""]
    if not rows:
        out.append("_no matches_")
        out.append("hint: FTS uses exact token match; try single word "
                   "or different word form")
        return "\n".join(out)
    for r in rows:
        aid = r.get("id", "?")
        title = _clip(r.get("title"), 120) or "(no title)"
        path = _clip(r.get("path"), 100)
        obj = _clip(r.get("object_full_name"), 80) or "-"
        snip = _clip(r.get("snippet"))
        out.append(f"## [{aid}] {title}")
        if obj != "-":
            out.append(f"object: {obj}")
        if path:
            out.append(f"path:   {path}")
        if snip:
            out.append(f"> {snip}")
        out.append("")
    return "\n".join(out)


def _self_test():
    print("=== help_search.py self-test ===")
    rows = run("заказ поставщику")
    print(f"live('заказ поставщику'): {len(rows)} rows")
    if rows:
        first = rows[0]
        print(f"  first: id={first.get('id')} title={_clip(first.get('title'), 60)!r}")

    rows2 = run("маркировка")
    print(f"live('маркировка'): {len(rows2)} rows")

    rows3 = run("zzz_nonexistent_xyz")
    print(f"live('zzz_nonexistent_xyz'): {len(rows3)} rows (expected 0)")

    text = render("заказ поставщику", rows[:2])
    print("render sample (first 5 lines):")
    for line in text.splitlines()[:5]:
        print(f"  {line}")

    print("done")


def main(argv):
    if len(argv) < 2:
        print('usage: py cli/help_search.py "query" [limit]', file=sys.stderr)
        return 2
    query = argv[1]
    limit = int(argv[2]) if len(argv) > 2 else 10
    rows = run(query, limit=limit)
    print(render(query, rows))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _self_test()
    else:
        sys.exit(main(sys.argv))