#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reestr_registry.py — реестр регистров, функциональных опций и констант из struct.db.

Соответствует ТЗ tasks/zadanie_registry.md.
Читает только МЕТАДАННЫЕ (objects, attributes). Данные ИБ не используются.

Запуск:
    py cli/reestr_registry.py --diagnose
    py cli/reestr_registry.py

Выходной файл по умолчанию: docs/reestr_registry.md
"""

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DEFAULT = ROOT / "struct" / "data" / "struct.db"
OUT_DEFAULT = ROOT / "docs" / "reestr_registry.md"

KIND_REG_ACC = "РегистрНакопления"
KIND_REG_INF = "РегистрСведений"
KIND_FOPT = "ФункциональнаяОпция"
KIND_CONST = "Константа"
ALL_KINDS = (KIND_REG_ACC, KIND_REG_INF, KIND_FOPT, KIND_CONST)

NO_SS_TITLE = "Без подсистемы"
NON_USED_PREFIX = "(не используется)"
DELETE_PREFIX = "Удалить"


# --------------------------------------------------------------------------
# вспомогательное
# --------------------------------------------------------------------------

def is_not_used(name, synonym):
    return (name or "").startswith(DELETE_PREFIX) or \
           (synonym or "").startswith(NON_USED_PREFIX)


def parse_subsystems(row):
    """subsystem — короткое имя ('CRM'), subsystem_path — 'Подсистема.CRM'."""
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


def normalize_kind(value):
    """Вид регистра накопления: Остатки/Обороты — как есть в метаданных."""
    v = (value or "").strip()
    low = v.lower()
    if low.startswith("ост"):
        return "остатки"
    if low.startswith("обор"):
        return "обороты"
    return v


def normalize_periodicity(value):
    """Вид регистра сведений: Непериодический / периодический (День, Месяц, Секунда, ...)."""
    v = (value or "").strip()
    if not v:
        return ""
    if v.lower().startswith("непериодич"):
        return "непериодический"
    return "периодический"


# --------------------------------------------------------------------------
# загрузка объектов
# --------------------------------------------------------------------------

def load_objects(con):
    placeholders = ", ".join("?" * len(ALL_KINDS))
    rows = con.execute(f"""
        SELECT id, kind, name, synonym, full_name, register_kind, periodicity,
               subsystem, subsystem_path
        FROM objects
        WHERE kind IN ({placeholders})
    """, ALL_KINDS).fetchall()

    items, seen, duplicates = {}, set(), []
    for r in rows:
        key = (r["kind"], r["name"])  # уникальность внутри вида метаданных
        if key in seen:
            duplicates.append(r["name"])
            continue
        seen.add(key)
        items[key] = {
            "id": r["id"],
            "kind": r["kind"],
            "name": r["name"],
            "full_name": r["full_name"],
            "synonym": (r["synonym"] or "").strip(),
            "subsystems": parse_subsystems(r),
            "reg_kind": "",
            "parts": [],  # [измерения, ресурсы] — только для регистров накопления
        }
    return items, duplicates


# --------------------------------------------------------------------------
# вид регистра
# --------------------------------------------------------------------------

def load_register_kinds(con, items):
    """Накопления: register_kind (Остатки/Обороты).
    Сведения: periodicity (Непериодический/День/Месяц/Секунда/Год/Квартал/...)."""
    rows = con.execute("""
        SELECT kind, name, register_kind, periodicity
        FROM objects
        WHERE kind IN (?, ?)
    """, (KIND_REG_ACC, KIND_REG_INF)).fetchall()
    for r in rows:
        it = items.get((r["kind"], r["name"]))
        if not it:
            continue
        if r["kind"] == KIND_REG_ACC:
            it["reg_kind"] = normalize_kind(r["register_kind"])
        else:
            it["reg_kind"] = normalize_periodicity(r["periodicity"])


# --------------------------------------------------------------------------
# измерения и ресурсы (регистры накопления)
# --------------------------------------------------------------------------

def load_register_parts(con, items):
    """Реквизиты верхнего уровня с role='dimension'/'resource' у регистров накопления."""
    reg_ids = [it["id"] for it in items.values() if it["kind"] == KIND_REG_ACC]
    if not reg_ids:
        return
    placeholders = ", ".join("?" * len(reg_ids))
    rows = con.execute(f"""
        SELECT object_id, name, role
        FROM attributes
        WHERE object_id IN ({placeholders})
          AND (tabular_section IS NULL OR tabular_section = '')
    """, reg_ids).fetchall()

    dims, res = defaultdict(list), defaultdict(list)
    id_to_item = {it["id"]: it for it in items.values() if it["kind"] == KIND_REG_ACC}
    for r in rows:
        it = id_to_item.get(r["object_id"])
        if not it:
            continue
        role = (r["role"] or "").strip().lower()
        if role == "dimension":
            dims[r["object_id"]].append(r["name"])
        elif role == "resource":
            res[r["object_id"]].append(r["name"])

    for it in id_to_item.values():
        it["parts"] = [
            ", ".join(sorted(dims.get(it["id"], []))) or "—",
            ", ".join(sorted(res.get(it["id"], []))) or "—",
        ]


# --------------------------------------------------------------------------
# рендер
# --------------------------------------------------------------------------

def _cell(v):
    return str(v).replace("|", "\\|")


def _synonym_cell(it):
    syn = it["synonym"] or it["name"]
    if is_not_used(it["name"], it["synonym"]):
        syn += " [неисп]"
    return syn


def _rows_by_subsystem(items, kinds):
    by_ss = defaultdict(list)
    for it in items.values():
        if it["kind"] not in kinds:
            continue
        for s in (it["subsystems"] or [NO_SS_TITLE]):
            by_ss[s].append(it)
    sections = sorted(k for k in by_ss if k != NO_SS_TITLE)
    if NO_SS_TITLE in by_ss:
        sections.append(NO_SS_TITLE)
    return by_ss, sections


def render_table(lines, title, items, kinds, extra_cols=None, extra_getter=None):
    by_ss, sections = _rows_by_subsystem(items, kinds)
    if not by_ss:
        return
    header = ["kind", "full_name", "synonym", "subsystem", "вид"]
    if extra_cols:
        header += extra_cols
    lines += [
        f"## {title}", "",
        "| " + " | ".join(header) + " |",
        "|---" * len(header) + "|",
    ]
    for ss in sections:
        lines += [f"### {ss}", ""]
        for it in sorted(by_ss[ss], key=lambda x: x["name"]):
            row = [it["kind"], it["full_name"], _synonym_cell(it),
                   ", ".join(it["subsystems"]), it["reg_kind"]]
            if extra_getter:
                row += extra_getter(it)
            lines.append("| " + " | ".join(_cell(c) for c in row) + " |")
        lines.append("")


def render(items, duplicates, out_path):
    lines = ["# Реестр регистров, функциональных опций и констант", ""]

    has_parts = any(it["parts"] for it in items.values())
    render_table(
        lines, "Регистры", items, (KIND_REG_ACC, KIND_REG_INF),
        extra_cols=["измерения; ресурсы"] if has_parts else None,
        extra_getter=(lambda it: ["; ".join(it["parts"])]
                      if it["kind"] == KIND_REG_ACC else ["—"]) if has_parts else None,
    )
    render_table(lines, "Функциональные опции", items, (KIND_FOPT,))
    render_table(lines, "Константы", items, (KIND_CONST,))

    # --- самопроверка ---
    lines += ["## Самопроверка", ""]
    for kind in ALL_KINDS:
        n = sum(1 for it in items.values() if it["kind"] == kind)
        lines.append(f"- {kind}: **{n}**")

    by_ss, sections = _rows_by_subsystem(items, ALL_KINDS)
    lines.append("- Количество по подсистемам (сводно по трём таблицам):")
    for ss in sections:
        lines.append(f"  - {ss}: {len(by_ss[ss])}")

    no_kind = sorted(it["name"] for it in items.values()
                     if it["kind"] in (KIND_REG_ACC, KIND_REG_INF)
                     and not it["reg_kind"])
    lines.append(f"- Регистры без вида ({len(no_kind)}):")
    lines += [f"  - {n}" for n in no_kind] or ["  - —"]

    mp = sorted(it["name"] for it in items.values() if it["name"].endswith("МП"))
    lines.append(f"- Объекты с суффиксом «МП» ({len(mp)}):")
    lines += [f"  - {n}" for n in mp] or ["  - —"]

    lines.append(f"- Дубликаты по имени в пределах вида ({len(duplicates)}):")
    for n in sorted(set(duplicates)):
        lines.append(f"  - {n}")
    if not duplicates:
        lines.append("  - —")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# --------------------------------------------------------------------------
# диагностика
# --------------------------------------------------------------------------

def diagnose(con):
    for kind in ALL_KINDS:
        n = con.execute("SELECT COUNT(*) FROM objects WHERE kind = ?", (kind,)).fetchone()[0]
        print(f"=== {kind}: {n} объектов ===")
        for r in con.execute("""
            SELECT name, synonym, register_kind, periodicity, subsystem
            FROM objects WHERE kind = ? ORDER BY name LIMIT 5
        """, (kind,)):
            print(f"  {dict(r)}")
        print()

    print("=== register_kind (РегистрНакопления) ===")
    for r in con.execute("""
        SELECT register_kind AS kv, COUNT(*) AS n FROM objects
        WHERE kind = ? GROUP BY kv ORDER BY n DESC
    """, (KIND_REG_ACC,)):
        print(f"  {r['kv']!r}: {r['n']}")

    print("\n=== periodicity (РегистрСведений) ===")
    for r in con.execute("""
        SELECT periodicity AS pv, COUNT(*) AS n FROM objects
        WHERE kind = ? GROUP BY pv ORDER BY n DESC
    """, (KIND_REG_INF,)):
        print(f"  {r['pv']!r}: {r['n']}")

    print("\n=== attributes.role (для РегистрНакопления) ===")
    for r in con.execute("""
        SELECT a.role, COUNT(*) AS n
        FROM attributes a JOIN objects o ON o.id = a.object_id
        WHERE o.kind = ?
        GROUP BY a.role ORDER BY n DESC
    """, (KIND_REG_ACC,)):
        print(f"  {r['role']!r}: {r['n']}")

    print("\n=== объекты с суффиксом «МП» (первые 5 по видам) ===")
    for kind in ALL_KINDS:
        rows = con.execute("""
            SELECT name FROM objects WHERE kind = ? AND name LIKE '%МП' LIMIT 5
        """, (kind,)).fetchall()
        if rows:
            print(f"  {kind}: " + ", ".join(r["name"] for r in rows))


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Реестр регистров, опций и констант из struct.db")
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

        items, dups = load_objects(con)
        if not items:
            sys.exit("объектов не найдено — проверь --diagnose")

        load_register_kinds(con, items)
        load_register_parts(con, items)
        out = render(items, dups, args.out)

        n_no_kind = sum(1 for it in items.values()
                        if it["kind"] in (KIND_REG_ACC, KIND_REG_INF)
                        and not it["reg_kind"])
        n_not_used = sum(1 for it in items.values()
                         if is_not_used(it["name"], it["synonym"]))
        print(f"объектов: {len(items)}, дубликатов: {len(dups)}", file=sys.stderr)
        print(f"[неисп]: {n_not_used}, регистров без вида: {n_no_kind}", file=sys.stderr)
        print(f"записано: {out}", file=sys.stderr)
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
