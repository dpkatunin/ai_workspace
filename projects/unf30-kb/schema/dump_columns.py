"""
dump_columns.py — однократный снимок схемы struct.db и help.db в JSON.
Запуск:  py schema/dump_columns.py
Выход:   schema/columns.json
"""
import json
import sqlite3
import sys
from pathlib import Path

TABLES = {
    "struct": [
        "objects", "objects_fts", "attributes", "attribute_types",
        "object_links", "movements", "tabular_sections",
        "predefined", "enum_values",
    ],
    "help": [
        "help_articles", "help_articles_fts", "help_links",
    ],
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def dump(db_path, tables):
    log(f"open: {db_path}")
    con = sqlite3.connect(db_path)
    out = {}
    for t in tables:
        try:
            rows = list(con.execute(f"PRAGMA table_info({t})"))
            if not rows:
                log(f"  {t}: таблица не найдена")
                continue
            out[t] = [
                {"cid": r[0], "name": r[1], "type": r[2],
                 "notnull": r[3], "pk": r[5]}
                for r in rows
            ]
            log(f"  {t}: " + ", ".join(r[1] for r in rows))
        except sqlite3.Error as e:
            log(f"  {t}: ошибка {e}")
    con.close()
    return out


def main():
    root = Path(__file__).resolve().parent.parent
    out_path = Path(__file__).resolve().parent / "columns.json"
    log(f"root: {root}")

    sources = [
        ("struct", root / "struct" / "data" / "struct.db"),
        ("help",   root / "help"   / "data" / "help.db"),
    ]
    result = {}
    for alias, p in sources:
        if not p.exists():
            log(f"{alias}: НЕ НАЙДЕНО {p}")
            continue
        log(f"--- {alias} ---")
        result[alias] = dump(str(p), TABLES[alias])

    log(f"result keys: {list(result.keys())}")
    text = json.dumps(result, ensure_ascii=False, indent=2)
    log(f"json size: {len(text)} байт")

    out_path.write_text(text, encoding="utf-8")
    log(f"записано: {out_path} ({out_path.stat().st_size} байт)")


if __name__ == "__main__":
    main()