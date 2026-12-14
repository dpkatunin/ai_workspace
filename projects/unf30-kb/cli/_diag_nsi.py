import sqlite3

con = sqlite3.connect("struct/data/struct.db")

print("=== Похожие на 'Присоединенные файлы' ===")
pat = "%рикреп%Файл%"
rows = con.execute(
    "SELECT kind, full_name, synonym FROM objects "
    "WHERE name LIKE ? OR synonym LIKE ?",
    (pat, pat),
).fetchall()
if not rows:
    print("  (не найдено)")
for r in rows:
    print(f"  {r[0]} | {r[1]} | {r[2]}")

print("\n=== Перечисления без значений ===")
rows = con.execute(
    "SELECT o.full_name, o.synonym FROM objects o "
    "WHERE o.kind='Перечисление' AND NOT EXISTS "
    "  (SELECT 1 FROM enum_values ev WHERE ev.object_id=o.id) "
    "ORDER BY o.full_name"
).fetchall()
for r in rows:
    print(f"  {r[0]} ({r[1]})")

print("\n=== Похожие на 'Присоедин' вообще ===")
pat = "%рикреп%"
rows = con.execute(
    "SELECT kind, COUNT(*) FROM objects "
    "WHERE name LIKE ? GROUP BY kind ORDER BY 2 DESC",
    (pat,),
).fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")