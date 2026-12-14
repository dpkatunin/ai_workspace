import sqlite3
con = sqlite3.connect("struct/data/struct.db")
for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
    print(r[0])
print("--- objects columns ---")
for r in con.execute("PRAGMA table_info(objects)"):
    print(r)
