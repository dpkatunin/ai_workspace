"""
validate.py — сверка артефакта с БД: все имена объектов должны быть в objects.full_name.

Использование:  py cli/validate.py docs/instructions/xxx.md [--strict]
Не строгий режим: печатает отчёт, exit 0 даже при unknown.
Строгий (--strict): exit 1 при любом unknown (для CI / приёмки).
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import kb_core

QUERIES_PATH = ROOT / "queries" / "queries.sql"

KINDS = (
    "Документ", "Справочник", "РегистрНакопления", "РегистрСведений",
    "РегистрБухгалтерии", "РегистрРасчета", "Отчет", "Обработка",
    "ПланСчетов", "ПланВидовХарактеристик", "ПланВидовРасчета",
    "Перечисление", "БизнесПроцесс", "Задача", "Константа",
)
NAME_RE = re.compile(
    r"\b(" + "|".join(KINDS) + r")\.([А-ЯЁA-Z][\w]+)"
)


def extract_names(text):
    """Returns ordered list of unique (kind, name, full_name) tuples."""
    seen = {}
    for m in NAME_RE.finditer(text):
        kind, name = m.group(1), m.group(2)
        full = f"{kind}.{name}"
        if full not in seen:
            seen[full] = (kind, name)
    return [(k, n, f"{k}.{n}") for (k, n) in seen.values()]


def check_against_db(names):
    """Splits into (confirmed, unknown). Uses direct SELECT, not LIKE."""
    queries = kb_core.load_queries(QUERIES_PATH)
    import sqlite3
    from paths import get_struct_db
    con = sqlite3.connect(str(get_struct_db()))
    try:
        cur = con.cursor()
        confirmed, unknown = [], []
        for kind, name, full in names:
            row = cur.execute(
                "SELECT 1 FROM objects WHERE full_name = ? LIMIT 1",
                (full,)).fetchone()
            (confirmed if row else unknown).append(full)
        return confirmed, unknown
    finally:
        con.close()


def render(path, names, confirmed, unknown):
    out = [f"# validate: {path.name}", ""]
    out.append(f"_names found: {len(names)}; confirmed: {len(confirmed)}; "
               f"unknown: {len(unknown)}_")
    out.append("")
    if confirmed:
        out.append("## confirmed")
        for n in confirmed:
            out.append(f"- {n}")
        out.append("")
    if unknown:
        out.append("## unknown (not in objects.full_name)")
        for n in unknown:
            out.append(f"- {n}")
        out.append("")
        out.append("_hint: check spelling, or object may belong to Розница "
                   "rather than УНФ_")
    else:
        out.append("_all names confirmed_")
    return "\n".join(out)


def _self_test():
    print("=== validate.py self-test ===")
    sample = """
    Используем Документ.ЗаказПоставщику для оформления заказа.
    Далее создаём на основании Документ.ПоступлениеТоваровУслуг.
    Остатки смотрим в РегистрНакопления.Запасы.
    Вымышленный: Документ.НесуществующийДокумент.
    Похожий на Розницу: Справочник.НастройкиРМК.
    """
    names = extract_names(sample)
    print(f"extract_names: {len(names)} unique")
    for k, n, f in names:
        print(f"  {f}")

    confirmed, unknown = check_against_db(names)
    print(f"confirmed: {len(confirmed)}")
    for n in confirmed:
        print(f"  {n}")
    print(f"unknown: {len(unknown)}")
    for n in unknown:
        print(f"  {n}")

    assert "Документ.ЗаказПоставщику" in confirmed, "expected confirmed ЗаказПоставщику"
    assert "Документ.НесуществующийДокумент" in unknown, "expected unknown Несуществующий"

    md = render(Path("sample.md"), names, confirmed, unknown)
    print("render first 5 lines:")
    for line in md.splitlines()[:5]:
        print(f"  {line}")

    print("done")


def main(argv):
    strict = "--strict" in argv
    args = [a for a in argv if a != "--strict"]
    if len(args) < 2:
        print("usage: py cli/validate.py <artifact.md> [--strict]", file=sys.stderr)
        return 2
    path = Path(args[1])
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        print(f"artifact not found: {path}", file=sys.stderr)
        return 2

    text = path.read_text(encoding="utf-8")
    names = extract_names(text)
    if not names:
        print(f"validate: no metadata names found in {path}", file=sys.stderr)
        return 0

    confirmed, unknown = check_against_db(names)
    print(render(path, names, confirmed, unknown))

    if strict and unknown:
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        _self_test()
    else:
        sys.exit(main(sys.argv))