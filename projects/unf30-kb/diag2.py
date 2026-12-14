import sqlite3, json
con = sqlite3.connect("struct/data/struct.db")
con.row_factory = sqlite3.Row

q = """SELECT full_name, synonym, comment, properties_json FROM objects
       WHERE full_name IN
       ('Документ.ЗаказПокупателя',
        'РегистрБухгалтерии.Управленческий',
        'Отчет.КнигаУчетаДоходовИРасходов',
        'Документ.ВедомостьНаВыплатуЗарплатыВБанк')"""
for r in con.execute(q):
    print("==", r["full_name"])
    print("  synonym:", r["synonym"])
    print("  comment:", repr(r["comment"]))
    pj = r["properties_json"]
    if pj:
        try:
            d = json.loads(pj)
            print("  props keys:", list(d.keys())[:20])
            for k in ("description", "descr", "synonym", "comment"):
                if k in d:
                    print("   ", k, "=", repr(d[k])[:200])
        except Exception as e:
            print("  props parse error:", e)

print("--- config sample ---")
for r in con.execute("SELECT * FROM config LIMIT 20"):
    print(tuple(r))
