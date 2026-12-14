#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reestr_nsi.py — реестр справочников и перечислений из struct.db.

Соответствует ТЗ tasks/zadanie_nsi.md.
Читает только МЕТАДАННЫЕ. Данные ИБ не используются.

Запуск:
    py cli/reestr_nsi.py --diagnose
    py cli/reestr_nsi.py

Выходной файл по умолчанию: docs/reestr_nsi.md
"""

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DEFAULT = ROOT / "struct" / "data" / "struct.db"
OUT_DEFAULT = ROOT / "docs" / "reestr_nsi.md"

NO_SS_TITLE = "Без подсистемы"
DEL_PREFIX = "Удалить"


# --------------------------------------------------------------------------
# утилиты
# --------------------------------------------------------------------------

def parse_subsystems(row):
    sub = (row["subsystem"] or "").strip()
    path = (row["subsystem_path"] or "").strip()
    if sub:
        parts = [c.strip() for c in sub.split(";") if c.strip()]
        return list(dict.fromkeys(parts))
    if path:
        parts = path.split(".")
        if len(parts) > 1:
            return [parts[1].strip()]
        return [path.strip()]
    return []


def _cell(v):
    return str(v).replace("|", "\\|")


def load_objects(con, kind):
    rows = con.execute("""
        SELECT id, name, full_name, synonym, subsystem, subsystem_path
        FROM objects
        WHERE kind = ?
        ORDER BY name
    """, (kind,)).fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "name": r["name"],
            "full_name": r["full_name"],
            "synonym": (r["synonym"] or "").strip(),
            "subsystems": parse_subsystems(r),
            "is_del": r["name"].startswith(DEL_PREFIX),
            "poly": False,
            "view_attrs": [],     # [(attr_name, enum_type_full_name), ...]
            "view_values": [],
            "owner": "",
            "values": [],
        })
    return out


def enum_values_by_id(con, obj_id):
    rows = con.execute(
        "SELECT name FROM enum_values WHERE object_id = ? ORDER BY id",
        (obj_id,),
    ).fetchall()
    return [r["name"] for r in rows]


def enum_values_by_full_name(con, full_name):
    row = con.execute(
        "SELECT id FROM objects WHERE full_name = ?", (full_name,)
    ).fetchone()
    if not row:
        return []
    return enum_values_by_id(con, row["id"])


# --------------------------------------------------------------------------
# загрузка
# --------------------------------------------------------------------------

def load_enum_values(con, enums):
    for e in enums:
        e["values"] = enum_values_by_id(con, e["id"])


def load_catalog_attrs(con, catalogs):
    by_id = {c["id"]: c for c in catalogs}

    # Владелец: реквизит с name='Владелец', тип Справочник.* / Документ.*
    for r in con.execute("""
        SELECT a.object_id, at.type_name
        FROM attributes a
        JOIN attribute_types at ON at.attribute_id = a.id
        WHERE a.name = 'Владелец'
          AND (a.tabular_section IS NULL OR a.tabular_section = '')
    """):
        c = by_id.get(r["object_id"])
        if not c or not r["type_name"]:
            continue
        parts = [p.strip() for p in r["type_name"].split(",") if p.strip()]
        owners = [p for p in parts if p.startswith(("Справочник.", "Документ."))]
        if owners:
            c["owner"] = ", ".join(dict.fromkeys(owners))

    # Вид*: реквизит с именем 'Вид…' и типом Перечисление.*
    for r in con.execute("""
        SELECT a.object_id, a.name AS attr_name, at.type_name
        FROM attributes a
        JOIN attribute_types at ON at.attribute_id = a.id
        WHERE a.name LIKE 'Вид%'
          AND (a.tabular_section IS NULL OR a.tabular_section = '')
          AND at.type_name LIKE 'Перечисление.%'
    """):
        c = by_id.get(r["object_id"])
        if c:
            c["view_attrs"].append((r["attr_name"], r["type_name"]))

    for c in catalogs:
        if not c["view_attrs"]:
            continue
        c["poly"] = True
        seen = set()
        for _, type_name in c["view_attrs"]:
            for v in enum_values_by_full_name(con, type_name):
                if v not in seen:
                    c["view_values"].append(v)
                    seen.add(v)


# --------------------------------------------------------------------------
# рендер
# --------------------------------------------------------------------------

def kind_cell(item, kind_label):
    parts = [kind_label]
    if item["poly"]:
        parts.append("[поли]")
    if item["is_del"]:
        parts.append("[неисп]")
    return " ".join(parts)


def catalog_last_cell(c):
    pieces = []
    if c["owner"]:
        pieces.append(f"Владелец: {c['owner']}")
    if c["poly"]:
        if c["view_values"]:
            pieces.append("Виды: " + ", ".join(c["view_values"]))
        else:
            pieces.append("Виды: — (не выгружены)")
    return " | ".join(pieces)


def enum_last_cell(e):
    return ", ".join(e["values"]) if e["values"] else "— (пусто)"


def render_table(items, kind_label, last_fn):
    by_ss = defaultdict(list)
    for it in items:
        for ss in (it["subsystems"] or [NO_SS_TITLE]):
            by_ss[ss].append(it)

    sections = sorted(k for k in by_ss if k != NO_SS_TITLE)
    if NO_SS_TITLE in by_ss:
        sections.append(NO_SS_TITLE)

    lines = []
    for ss in sections:
        rows = sorted(by_ss[ss], key=lambda x: x["name"])
        lines += [
            f"### {ss}", "",
            "| kind | full_name | synonym | subsystem | владелец/значения |",
            "|---|---|---|---|---|",
        ]
        for it in rows:
            cells = [
                kind_cell(it, kind_label),
                it["full_name"],
                it["synonym"],
                ", ".join(it["subsystems"]),
                last_fn(it),
            ]
            lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
        lines.append("")
    return lines, by_ss, sections


def render(catalogs, enums, out_path):
    lines = ["# Реестр справочников и перечислений конфигурации", ""]

    lines += ["## Справочники", ""]
    cat_lines, cat_by_ss, cat_sections = render_table(catalogs, "Справочник", catalog_last_cell)
    lines += cat_lines

    lines += ["## Перечисления", ""]
    enum_lines, enum_by_ss, enum_sections = render_table(enums, "Перечисление", enum_last_cell)
    lines += enum_lines

    # --- самопроверка ---
    lines += ["## Самопроверка", ""]
    lines.append(f"- Всего справочников: **{len(catalogs)}**")
    lines.append(f"- Всего перечислений: **{len(enums)}**")
    lines.append("")
    lines.append("- Справочники по подсистемам:")
    for ss in cat_sections:
        lines.append(f"  - {ss}: {len(cat_by_ss[ss])}")
    lines.append("- Перечисления по подсистемам:")
    for ss in enum_sections:
        lines.append(f"  - {ss}: {len(enum_by_ss[ss])}")

    empty_enums = sorted(e["full_name"] for e in enums if not e["values"])
    lines.append(f"- Перечисления без значений ({len(empty_enums)}):")
    lines += [f"  - {n}" for n in empty_enums] or ["  - —"]

    same_cat = sorted(c["name"] for c in catalogs
                      if c["synonym"] and c["synonym"] == c["name"])
    lines.append(f"- Справочники с синонимом == имени ({len(same_cat)}):")
    lines += [f"  - {n}" for n in same_cat] or ["  - —"]

    mp_cat = sorted(c["name"] for c in catalogs if "МП" in c["name"])
    mp_enum = sorted(e["name"] for e in enums if "МП" in e["name"])
    lines.append(f"- Объекты с «МП» в имени — справочники ({len(mp_cat)}):")
    lines += [f"  - {n}" for n in mp_cat] or ["  - —"]
    lines.append(f"- Объекты с «МП» в имени — перечисления ({len(mp_enum)}):")
    lines += [f"  - {n}" for n in mp_enum] or ["  - —"]

    poly = sorted((c for c in catalogs if c["poly"]), key=lambda x: x["name"])
    lines.append(f"- Справочники с маркером [поли] ({len(poly)}):")
    if poly:
        for c in poly:
            attrs = ", ".join(a for a, _ in c["view_attrs"])
            vals = ", ".join(c["view_values"]) if c["view_values"] else "— (не выгружены)"
            lines.append(f"  - {c['full_name']} [{attrs}]: {vals}")
    else:
        lines.append("  - —")

    unloaded = sorted((c for c in catalogs if c["view_attrs"] and not c["view_values"]),
                      key=lambda x: x["name"])
    lines.append(f"- Реквизит «Вид*» есть, значения не выгружены ({len(unloaded)}):")
    if unloaded:
        for c in unloaded:
            attrs = ", ".join(a for a, _ in c["view_attrs"])
            lines.append(f"  - {c['full_name']} [{attrs}]")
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
    print("=== Справочники по подсистемам (top-15) ===")
    for r in con.execute("""
        SELECT COALESCE(NULLIF(subsystem,''), '(пусто)') AS ss, COUNT(*) AS n
        FROM objects WHERE kind='Справочник'
        GROUP BY ss ORDER BY n DESC LIMIT 15
    """):
        print(f"  {r['ss']}: {r['n']}")

    print("\n=== Перечисления по подсистемам (top-15) ===")
    for r in con.execute("""
        SELECT COALESCE(NULLIF(subsystem,''), '(пусто)') AS ss, COUNT(*) AS n
        FROM objects WHERE kind='Перечисление'
        GROUP BY ss ORDER BY n DESC LIMIT 15
    """):
        print(f"  {r['ss']}: {r['n']}")

    n_owner = con.execute("""
        SELECT COUNT(DISTINCT a.object_id) FROM attributes a
        JOIN objects o ON o.id = a.object_id
        WHERE o.kind='Справочник' AND a.name='Владелец'
          AND (a.tabular_section IS NULL OR a.tabular_section='')
    """).fetchone()[0]
    print(f"\nСправочников с реквизитом 'Владелец': {n_owner}")

    n_vid = con.execute("""
        SELECT COUNT(DISTINCT a.object_id) FROM attributes a
        JOIN objects o ON o.id = a.object_id
        JOIN attribute_types at ON at.attribute_id = a.id
        WHERE o.kind='Справочник'
          AND a.name LIKE 'Вид%'
          AND (a.tabular_section IS NULL OR a.tabular_section='')
          AND at.type_name LIKE 'Перечисление.%'
    """).fetchone()[0]
    print(f"Справочников с реквизитом 'Вид*' типа Перечисление: {n_vid}")

    print("\nПримеры Вид*-перечислений:")
    for r in con.execute("""
        SELECT a.name AS attr, at.type_name, COUNT(DISTINCT a.object_id) AS n
        FROM attributes a
        JOIN objects o ON o.id = a.object_id
        JOIN attribute_types at ON at.attribute_id = a.id
        WHERE o.kind='Справочник'
          AND a.name LIKE 'Вид%'
          AND (a.tabular_section IS NULL OR a.tabular_section='')
          AND at.type_name LIKE 'Перечисление.%'
        GROUP BY a.name, at.type_name ORDER BY n DESC LIMIT 10
    """):
        print(f"  {r['attr']} → {r['type_name']}: {r['n']}")

    print("\n=== Префикс 'Удалить' ===")
    for kind in ("Справочник", "Перечисление"):
        n = con.execute(
            "SELECT COUNT(*) FROM objects WHERE kind=? AND name LIKE 'Удалить%'",
            (kind,),
        ).fetchone()[0]
        print(f"  {kind}: {n}")

    print("\n=== Пример 'ПрисоединенныеФайлы*' ===")
    for r in con.execute("""
        SELECT full_name, synonym FROM objects
        WHERE kind='Справочник' AND name LIKE 'ПрисоединенныеФайлы%' LIMIT 5
    """):
        print(f"  {r['full_name']}  ({r['synonym']})")

    print("\n=== Перечисления без значений ===")
    n_empty = con.execute("""
        SELECT COUNT(*) FROM objects o
        WHERE o.kind='Перечисление'
          AND NOT EXISTS (SELECT 1 FROM enum_values ev WHERE ev.object_id = o.id)
    """).fetchone()[0]
    print(f"  {n_empty}")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Реестр справочников и перечислений")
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

        catalogs = load_objects(con, "Справочник")
        enums = load_objects(con, "Перечисление")
        if not catalogs and not enums:
            sys.exit("нет справочников/перечислений — проверь --diagnose")

        load_enum_values(con, enums)
        load_catalog_attrs(con, catalogs)

        out = render(catalogs, enums, args.out)

        n_poly = sum(1 for c in catalogs if c["poly"])
        n_empty = sum(1 for e in enums if not e["values"])
        print(f"справочников: {len(catalogs)}, перечислений: {len(enums)}",
              file=sys.stderr)
        print(f"[поли]: {n_poly}, перечислений без значений: {n_empty}",
              file=sys.stderr)
        print(f"записано: {out}", file=sys.stderr)
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())