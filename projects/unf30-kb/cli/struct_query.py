"""
struct_query.py — раннер задач из tasks/*.txt.

Формат строки:  query_name | arg1=val1, arg2=val2
Пустые строки и строки, начинающиеся с #, игнорируются.
Несколько строк → вызовы подряд, склейка в один дайджест в out/.
Неизвестное имя или битая строка → fail-fast со списком доступных.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import kb_core

TASKS_DIR = ROOT / "tasks"
OUT_DIR = ROOT / "out"
QUERIES_PATH = ROOT / "queries" / "queries.sql"


def parse_task_line(line, lineno):
    stripped = line.split("#", 1)[0].strip()
    if not stripped:
        return None
    if "|" not in stripped:
        raise ValueError(f"line {lineno}: missing '|' separator: {line!r}")
    name, _, arg_str = stripped.partition("|")
    name = name.strip()
    params = {}
    if arg_str.strip():
        for pair in arg_str.split(","):
            pair = pair.strip()
            if not pair:
                continue
            if "=" not in pair:
                raise ValueError(f"line {lineno}: bad arg {pair!r} (expect key=value)")
            k, _, v = pair.partition("=")
            params[k.strip()] = v.strip()
    return name, params


def load_task_file(path):
    calls = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parsed = parse_task_line(line, i)
        if parsed is not None:
            calls.append(parsed)
    return calls


MAX_ROWS_PER_QUERY = 5
MAX_ROWS_TOTAL = 20


def format_markdown(task_file, results, full=False):
    lines = [f"# Digest: {task_file.name}", ""]
    total_shown = 0
    total_available = sum(len(rows) for _, _, rows in results)

    for name, params, rows in results:
        arg_str = ", ".join(f"{k}={v}" for k, v in params.items())
        if not rows:
            lines.append(f"## {name} ({arg_str}) — 0 rows")
            lines.append("_no data_")
            lines.append("")
            continue

        if full:
            show = rows
            truncated = False
        else:
            remaining = MAX_ROWS_TOTAL - total_shown
            if remaining <= 0:
                lines.append(f"## {name} ({arg_str}) — {len(rows)} rows, skipped (digest full)")
                lines.append("")
                continue
            cap = min(MAX_ROWS_PER_QUERY, remaining)
            show = rows[:cap]
            truncated = len(rows) > cap

        total_shown += len(show)
        header = f"## {name} ({arg_str}) — {len(show)} of {len(rows)} rows"
        lines.append(header)
        keys = list(show[0].keys())
        lines.append("| " + " | ".join(keys) + " |")
        lines.append("|" + "|".join("---" for _ in keys) + "|")
        for r in show:
            cells = [str(r.get(k, "")).replace("|", "\\|")[:120] for k in keys]
            lines.append("| " + " | ".join(cells) + " |")
        if truncated:
            lines.append(f"_... truncated: {len(rows) - len(show)} more rows_")
        lines.append("")

    if not full:
        lines.insert(1, f"_cap: {total_shown}/{total_available} rows shown_")
        lines.insert(2, "")
    return "\n".join(lines)


def run_task_file(task_path, queries, full=False):
    calls = load_task_file(task_path)
    if not calls:
        raise ValueError(f"task file empty: {task_path}")
    results = []
    for name, params in calls:
        print(f"  -> {name} ({params})", file=sys.stderr, flush=True)
        rows = kb_core.run_query(queries, name, params)
        if not rows and name == "help_search":
            print("     hint: no FTS match; try word-form variants",
                  file=sys.stderr, flush=True)
        results.append((name, params, rows))
    return format_markdown(task_path, results, full=full)


def main(argv):
    full = "--full" in argv
    argv_clean = [a for a in argv if a != "--full"]
    if len(argv_clean) < 2:
        print("usage: py cli/struct_query.py [--full] tasks/<file>.txt", file=sys.stderr)
        return 2
    task_path = Path(argv_clean[1])
    if not task_path.is_absolute():
        task_path = ROOT / task_path
    if not task_path.exists():
        print(f"task file not found: {task_path}", file=sys.stderr)
        return 2

    queries = kb_core.load_queries(QUERIES_PATH)
    try:
        md = run_task_file(task_path, queries, full=full)
    except (ValueError, KeyError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(exist_ok=True)
    out_path = OUT_DIR / (task_path.stem + "_digest.md")
    out_path.write_text(md, encoding="utf-8")
    print(f"written: {out_path} ({out_path.stat().st_size} bytes)", file=sys.stderr)
    return 0

def _self_test():
    print("=== struct_query.py self-test ===")
    cases = [
        ("objects_by_pattern | pattern=Заказ",
         ("objects_by_pattern", {"pattern": "Заказ"})),
        ("attrs_of | full_name=Документ.ЗаказПоставщику",
         ("attrs_of", {"full_name": "Документ.ЗаказПоставщику"})),
        ("help_search | query=заказ поставщику",
         ("help_search", {"query": "заказ поставщику"})),
        ("objects_by_kind | kind=Document, limit=5",
         ("objects_by_kind", {"kind": "Document", "limit": "5"})),
        ("# comment", None),
        ("", None),
    ]
    for inp, expected in cases:
        got = parse_task_line(inp, 1)
        status = "OK" if got == expected else f"FAIL got={got!r} expected={expected!r}"
        print(f"parse({inp!r}) -> {status}")

    try:
        parse_task_line("no_separator", 1)
        print("bad line: FAIL (no exception)")
    except ValueError as e:
        print(f"bad line: OK ({e})")

    queries = kb_core.load_queries(QUERIES_PATH)
    print(f"queries loaded: {len(queries)}")

    rows = kb_core.run_query(queries, "objects_by_pattern", {"pattern": "Заказ"})
    first = rows[0]["full_name"] if rows else "none"
    print(f"live objects_by_pattern('Заказ'): {len(rows)} rows, first={first}")

    try:
        kb_core.run_query(queries, "nope", {})
        print("unknown name: FAIL (no exception)")
    except KeyError as e:
        print(f"unknown name: OK ({e})")

    print("done")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _self_test()
    else:
        sys.exit(main(sys.argv))