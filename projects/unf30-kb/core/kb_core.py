"""
kb_core.py — stdlib-only ядро: парсинг queries.sql и исполнение запросов.

Контракт:
  • queries.sql — единственный источник метаданных (-- name / -- db / -- args / -- desc).
  • run_query(queries, name, params) → list[dict]. БД выбирается по -- db:.
  • FTS-параметр санитизируется здесь же: MATCH :param → '"tok1" "tok2"'.
  • Неизвестное имя или отсутствующий аргумент → исключение с понятным списком.
  • Деградация в пустой результат запрещена.
"""
import re
import sqlite3
import sys
from pathlib import Path

try:
    from .paths import STRUCT_DB, HELP_DB, get_struct_db, get_help_db
except ImportError:
    from paths import STRUCT_DB, HELP_DB, get_struct_db, get_help_db


_FTS_PARAM_RE = re.compile(r"\bMATCH\s+:(\w+)", re.IGNORECASE)


def _sanitize_fts(query: str) -> str:
    """Wrap each whitespace-token in double quotes for FTS5 safety.

    FTS5 rejects bare tokens containing '-' or other specials with
    'no such column'. Quoting also neutralises unicode61 lack of morphology
    at parse time — caller is expected to try word-form variants.
    """
    tokens = query.split()
    if not tokens:
        return '""'
    return " ".join(f'"{t}"' for t in tokens)


def load_queries(source):
    """Parse queries.sql. source: Path or str (raw text).

    Returns dict: name → {db, args, desc, sql}. Raises on missing -- db:.
    """
    text = source.read_text(encoding="utf-8") if isinstance(source, Path) else source
    blocks = re.split(r"^--\s*name:\s*", text, flags=re.MULTILINE)
    queries = {}
    for block in blocks[1:]:
        lines = block.splitlines()
        if not lines:
            continue
        name = lines[0].strip()
        db, args, desc, sql_lines = None, [], "", []
        for line in lines[1:]:
            if line.strip().startswith("--"):
                m = re.match(r"--\s*db:\s*(\w+)", line)
                if m:
                    db = m.group(1).strip()
                    continue
                m = re.match(r"--\s*args:\s*(.+)", line)
                if m:
                    args = [a.strip() for a in m.group(1).split(",") if a.strip()]
                    continue
                m = re.match(r"--\s*desc:\s*(.+)", line)
                if m:
                    desc = m.group(1).strip()
                    continue
                continue
            if line.strip():
                sql_lines.append(line)
        if not db:
            raise ValueError(f"query '{name}': missing '-- db:' marker")
        if db not in ("struct", "help"):
            raise ValueError(f"query '{name}': bad '-- db:' = {db!r} (struct|help)")
        queries[name] = {
            "db": db,
            "args": args,
            "desc": desc,
            "sql": "\n".join(sql_lines).strip().rstrip(";"),
        }
    return queries


def run_query(queries, name, params):
    """Execute a named query. Returns list[dict]."""
    if name not in queries:
        available = ", ".join(sorted(queries.keys()))
        raise KeyError(f"query '{name}' not found. available: {available}")
    q = queries[name]
    for req in q["args"]:
        if req not in params:
            raise ValueError(f"query '{name}': missing required arg '{req}'")

    actual = dict(params)
    m = _FTS_PARAM_RE.search(q["sql"])
    if m and m.group(1) in actual:
        actual[m.group(1)] = _sanitize_fts(str(actual[m.group(1)]))

    db_path = get_struct_db() if q["db"] == "struct" else get_help_db()
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(q["sql"], actual).fetchall()]
    finally:
        con.close()


# -------- self-test --------

_TEST_SQL = """
-- name: objects_by_pattern
-- db: struct
-- args: pattern
-- desc: test pattern search
SELECT id, full_name FROM objects
WHERE full_name LIKE '%'||:pattern||'%'
LIMIT 20;

-- name: help_search
-- db: help
-- args: query
-- desc: test fts search
SELECT id FROM help_articles_fts
WHERE help_articles_fts MATCH :query
LIMIT 10;
"""


def _self_test():
    print("=== kb_core.py self-test ===")

    cases = [
        ("заказ поставщику", '"заказ" "поставщику"'),
        ("Честный-знак", '"Честный-знак"'),
        ("", '""'),
        ("  a  b  ", '"a" "b"'),
    ]
    for inp, expected in cases:
        got = _sanitize_fts(inp)
        status = "OK" if got == expected else f"FAIL got={got!r}"
        print(f"sanitize({inp!r}) -> {status}")

    q = load_queries(_TEST_SQL)
    print(f"parsed queries: {sorted(q.keys())}")
    print(f"objects_by_pattern: db={q['objects_by_pattern']['db']} "
          f"args={q['objects_by_pattern']['args']}")
    print(f"help_search: db={q['help_search']['db']} "
          f"args={q['help_search']['args']}")

    try:
        run_query(q, "nope", {})
        print("unknown name: FAIL (no exception)")
    except KeyError as e:
        print(f"unknown name: OK ({e})")

    try:
        run_query(q, "objects_by_pattern", {})
        print("missing arg: FAIL (no exception)")
    except ValueError as e:
        print(f"missing arg: OK ({e})")

    print("done")


if __name__ == "__main__":
    _self_test()