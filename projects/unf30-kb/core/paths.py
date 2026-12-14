"""
paths.py — единственное место с путями к БД проекта unf30-kb.

Правило: fail-fast. Если БД не найдена — падение с понятным сообщением.
Деградация с пустым результатом запрещена (инцидент dump_columns.py).
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent

STRUCT_DB = ROOT / "struct" / "data" / "struct.db"
HELP_DB = ROOT / "help" / "data" / "help.db"


def _require(path, name):
    if not path.exists():
        print(f"paths: expected {name} at {path}, not found", file=sys.stderr)
        sys.exit(2)
    return path


def get_struct_db():
    return _require(STRUCT_DB, "struct.db")


def get_help_db():
    return _require(HELP_DB, "help.db")


def summary():
    """Diagnostic dict: paths and their existence state."""
    return {
        "ROOT": str(ROOT),
        "STRUCT_DB": {"path": str(STRUCT_DB), "exists": STRUCT_DB.exists()},
        "HELP_DB": {"path": str(HELP_DB), "exists": HELP_DB.exists()},
    }


if __name__ == "__main__":
    # Self-test: prints paths, checks existence, fail-fast if missing.
    print("=== paths.py self-test ===")
    s = summary()
    print(f"ROOT:      {s['ROOT']}")
    print(f"STRUCT_DB: {s['STRUCT_DB']['path']}  exists={s['STRUCT_DB']['exists']}")
    print(f"HELP_DB:   {s['HELP_DB']['path']}  exists={s['HELP_DB']['exists']}")
    get_struct_db()
    get_help_db()
    print("OK: both DBs present")