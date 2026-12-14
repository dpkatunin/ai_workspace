#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reestr_dokumenty.py — реестр документов конфигурации из struct.db.

Соответствует ТЗ tasks/zadanie_dokumenty.md.
Читает только МЕТАДАННЫЕ (objects, attributes, attribute_types, enum_values).
Данные ИБ (записи, движения) не используются.

Запуск:
    py cli/reestr_dokumenty.py --diagnose
    py cli/reestr_dokumenty.py

Выходной файл по умолчанию: docs/reestr_dokumenty.md
"""

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DEFAULT = ROOT / "struct" / "data" / "struct.db"
OUT_DEFAULT = ROOT / "docs" / "reestr_dokumenty.md"

# Проверяем оба реквизита; приоритет при выборе — перечисление перед справочником.
OPERATION_ATTRS = ("ХозяйственнаяОперация", "ВидОперации")

NON_USED_PREFIX = "(не используется)"
NO_SS_TITLE = "Без подсистемы"

DOC_KIND = "Документ"


# --------------------------------------------------------------------------
# документы
# --------------------------------------------------------------------------

def parse_subsystems(row):
    """subsystem — короткое имя ('CRM'), subsystem_path — 'Подсистема.CRM'."""
    sub = (row["subsystem"] or "").strip()
    path = (row["subsystem_path"] or "").strip()
    if sub:
        parts = [c.strip() for c in sub.split(";") if c.strip()]
        return list(dict.fromkeys(parts))
    if path:
        parts = path.split(".")
        # 'Подсистема.CRM.Продажи' -> 'CRM' (первый уровень после 'Подсистема')
        if len(parts) > 1:
            return [parts[1].strip()]
        return [path.strip()]
    return []


def load_documents(con):
    rows = con.execute("""
        SELECT id, name, full_name, synonym, subsystem, subsystem_path
        FROM objects
        WHERE kind = ?
    """, (DOC_KIND,)).fetchall()

    docs, seen, duplicates = {}, set(), []
    for r in rows:
        name = r["name"]
        if name in seen:
            duplicates.append(name)
            continue
        seen.add(name)
        docs[name] = {
            "id": r["id"],
            "name": name,
            "full_name": r["full_name"],
            "synonym": (r["synonym"] or "").strip(),
            "subsystems": parse_subsystems(r),
            "poly": False,
            "operations": [],
            "ops_unknown": False,
            "ops_reason": "",
        }
    return docs, duplicates


# --------------------------------------------------------------------------
# значения перечисления
# --------------------------------------------------------------------------

def enum_values(con, enum_full_name):
    """Синонимы значений перечисления (fallback — имя)."""
    row = con.execute(
        "SELECT id FROM objects WHERE full_name = ?", (enum_full_name,)
    ).fetchone()
    if not row:
        return []
    vals = con.execute(
        "SELECT name, synonym FROM enum_values WHERE object_id = ? ORDER BY id",
        (row["id"],),
    ).fetchall()
    return [(v["synonym"] or v["name"]) for v in vals]


# --------------------------------------------------------------------------
# полиморфизм: ВидОперации / ХозяйственнаяОперация
# --------------------------------------------------------------------------

def load_operations(con, docs):
    doc_by_id = {d["id"]: d for d in docs.values()}
    per_doc = defaultdict(list)  # doc_id -> [(attr_name, type_name), ...]

    for attr_name in OPERATION_ATTRS:
        rows = con.execute("""
            SELECT a.object_id, at.type_name
            FROM attributes a
            LEFT JOIN attribute_types at ON at.attribute_id = a.id
            WHERE a.name = ?
              AND (a.tabular_section IS NULL OR a.tabular_section = '')
        """, (attr_name,)).fetchall()
        for r in rows:
            per_doc[r["object_id"]].append((attr_name, r["type_name"]))

    for doc_id, pairs in per_doc.items():
        d = doc_by_id.get(doc_id)
        if not d:
            continue

        enums    = [(a, t) for a, t in pairs if t and t.startswith("Перечисление.")]
        catalogs = [(a, t) for a, t in pairs if t and t.startswith("Справочник.")]

        if enums:
            # приоритет — перечисление (у него значения в enum_values читаются)
            _, type_name = enums[0]
            vals = enum_values(con, type_name)
            if vals:
                d["poly"] = True
                d["operations"] = vals
            else:
                d["ops_unknown"] = True
                d["ops_reason"] = f"перечисление без значений: {type_name}"
        elif catalogs:
            attr_name, type_name = catalogs[0]
            d["ops_unknown"] = True
            d["ops_reason"] = (
                f"{attr_name} = {type_name}: элементы справочника — "
                f"данные ИБ, в struct.db отсутствуют"
            )
        else:
            d["ops_unknown"] = True
            d["ops_reason"] = "тип реквизита не определён"


# --------------------------------------------------------------------------
# рендер
# --------------------------------------------------------------------------

def _cell(v):
    return str(v).replace("|", "\\|")


def render(docs, duplicates, out_path):
    by_ss = defaultdict(list)
    for d in docs.values():
        for s in (d["subsystems"] or [NO_SS_TITLE]):
            by_ss[s].append(d)

    sections = sorted(k for k in by_ss if k != NO_SS_TITLE)
    if NO_SS_TITLE in by_ss:
        sections.append(NO_SS_TITLE)

    lines = ["# Реестр документов конфигурации", ""]
    for ss in sections:
        rows = sorted(by_ss[ss], key=lambda x: x["name"])
        lines += [
            f"## {ss}", "",
            "| kind | full_name | synonym | subsystem | операции |",
            "|---|---|---|---|---|",
        ]
        for d in rows:
            kind_cell = "Документ [поли]" if d["poly"] else "Документ"
            syn = d["synonym"]
            if syn.startswith(NON_USED_PREFIX):
                syn += " [неисп]"
            sub = ", ".join(d["subsystems"])
            ops = ", ".join(d["operations"]) if d["poly"] else ""
            lines.append(
                "| " + " | ".join(_cell(c) for c in
                                 (kind_cell, d["full_name"], syn, sub, ops)) + " |"
            )
        lines.append("")

    # --- самопроверка ---
    lines += ["## Самопроверка", "",
              f"- Всего документов: **{len(docs)}**",
              "- Количество по подсистемам:"]
    for ss in sections:
        lines.append(f"  - {ss}: {len(by_ss[ss])}")

    same = sorted(d["name"] for d in docs.values()
                  if d["synonym"] and d["synonym"] == d["name"])
    lines.append(f"- Синоним совпадает с именем ({len(same)}):")
    lines += [f"  - {n}" for n in same] or ["  - —"]

    mp = sorted(d["name"] for d in docs.values() if "МП" in d["name"])
    lines.append(f"- С суффиксом «МП» в имени ({len(mp)}):")
    lines += [f"  - {n}" for n in mp] or ["  - —"]

    lines.append(f"- Дубликаты по имени: {len(duplicates)}")
    for n in sorted(set(duplicates)):
        lines.append(f"  - {n}")

    poly = sorted((d for d in docs.values() if d["poly"]), key=lambda x: x["name"])
    lines.append(f"- Документы с маркером [поли] ({len(poly)}):")
    if poly:
        for d in poly:
            lines.append(f"  - {d['full_name']}: {', '.join(d['operations'])}")
    else:
        lines.append("  - —")

    unknown = sorted((d for d in docs.values() if d["ops_unknown"]),
                     key=lambda x: (x.get("ops_reason", ""), x["name"]))
    lines.append(f"- Операции не определены ({len(unknown)}):")
    if unknown:
        for d in unknown:
            lines.append(f"  - {d['name']} — {d.get('ops_reason', '?')}")
    else:
        lines.append("  - —")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# --------------------------------------------------------------------------
# диагностика
# --------------------------------------------------------------------------

def diagnose(con):
    print("=== Документы (первые 5) ===")
    for r in con.execute("""
        SELECT name, synonym, subsystem, subsystem_path
        FROM objects WHERE kind = ? LIMIT 5
    """, (DOC_KIND,)):
        print(f"  {dict(r)}")

    print("\n=== Распределение type_name у реквизитов операций ===")
    for r in con.execute("""
        SELECT at.type_name, COUNT(DISTINCT a.object_id) AS docs
        FROM attributes a
        JOIN objects o ON o.id = a.object_id
        LEFT JOIN attribute_types at ON at.attribute_id = a.id
        WHERE o.kind = ?
          AND a.name IN ('ВидОперации', 'ХозяйственнаяОперация')
          AND (a.tabular_section IS NULL OR a.tabular_section = '')
        GROUP BY at.type_name
        ORDER BY docs DESC
    """, (DOC_KIND,)):
        print(f"  {r['type_name']}: {r['docs']} док.")

    print("\n=== Перечисления со значениями (top-5) ===")
    for r in con.execute("""
        SELECT o.full_name AS enum_full, COUNT(*) AS n
        FROM enum_values ev
        JOIN objects o ON o.id = ev.object_id
        GROUP BY o.full_name ORDER BY n DESC LIMIT 5
    """):
        print(f"  {r['enum_full']}: {r['n']}")

    print("\n=== predefined (элементы справочников) ===")
    n = con.execute("SELECT COUNT(*) FROM predefined").fetchone()[0]
    print(f"  строк: {n}")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Реестр документов из struct.db")
    ap.add_argument("--db", default=str(DB_DEFAULT))
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--diagnose", action="store_true")
    args = ap.parse_args()

    if not Path(args.db).exists():
        sys.exit(f"not found: {args.db}")

    con = sqlite3.connect(args.db)
    con.row_factory = sqlite3.Row
    try:
        if args.diagnose:
            diagnose(con)
            return 0

        docs, dups = load_documents(con)
        if not docs:
            sys.exit("документов нет — проверь --diagnose")

        load_operations(con, docs)
        out = render(docs, dups, args.out)

        n_poly = sum(1 for d in docs.values() if d["poly"])
        n_unk  = sum(1 for d in docs.values() if d["ops_unknown"])
        print(f"документов: {len(docs)}, дубликатов: {len(dups)}",
              file=sys.stderr)
        print(f"[поли]: {n_poly}, не определено: {n_unk}", file=sys.stderr)
        print(f"записано: {out}", file=sys.stderr)
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())