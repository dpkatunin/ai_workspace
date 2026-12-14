"""
build_graph.py — построение schema_graph.json из struct.db и help.db.

Запуск:  python schema/build_graph.py
Выход:   schema/schema_graph.json  + компактная статистика в stderr

Скрипт адаптивный: колонки объектов, статей и связей определяются
через PRAGMA table_info по списку кандидатов. Ничего не хардкодим.
"""
import json
import sqlite3
import sys
from pathlib import Path


def cols(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def pick(columns, candidates):
    for c in candidates:
        if c in columns:
            return c
    return None


def build_struct(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    # --- objects: узлы ---
    oc = cols(con, "objects")
    o_id   = pick(oc, ["id", "object_id"])
    o_name = pick(oc, ["full_name", "fullname", "name"])
    o_kind = pick(oc, ["kind", "object_kind", "type"])
    if not o_id or not o_name:
        sys.exit(f"objects: не нашёл id/name. Колонки: {oc}")

    sql = f"SELECT {o_id}, {o_name}" + (f", {o_kind}" if o_kind else "") + " FROM objects"
    nodes = {}
    for r in con.execute(sql):
        nodes[r[0]] = {
            "id": r[0],
            "full_name": r[1],
            "kind": r[2] if o_kind else None,
        }
    print(f"objects:       {len(nodes):>7} узлов", file=sys.stderr)

    # --- object_links: рёбра ---
    edges = []
    for r in con.execute(
        "SELECT from_object_id, link_type, to_full_name, to_object_id FROM object_links"
    ):
        src = nodes.get(r[0])
        if not src:
            continue  # ссылка из объекта, которого нет в выгрузке
        if r[3] and r[3] in nodes:
            dst_id, dst_name, resolved = r[3], nodes[r[3]]["full_name"], True
        else:
            dst_id, dst_name, resolved = None, r[2], False
        edges.append({
            "src": src["full_name"],
            "type": r[1],
            "dst": dst_name,
            "dst_id": dst_id,
            "resolved": resolved,
        })
    resolved = sum(1 for e in edges if e["resolved"])
    print(f"object_links:  {len(edges):>7} рёбер, резолвнуто {resolved}", file=sys.stderr)

    # --- movements: документ -> регистр ---
    mov = []
    for r in con.execute(
        "SELECT document_id, register_full_name, register_kind FROM movements"
    ):
        src = nodes.get(r[0])
        if not src:
            continue
        mov.append({
            "src": src["full_name"],
            "type": "MOVES_TO",
            "dst": r[1],
            "register_kind": r[2],
        })
    print(f"movements:     {len(mov):>7} рёбер", file=sys.stderr)

    con.close()
    return {
        "source": "struct.db",
        "stats": {
            "nodes": len(nodes),
            "edges": len(edges),
            "edges_resolved": resolved,
            "movements": len(mov),
        },
        "nodes": list(nodes.values()),
        "edges": edges,
        "movements": mov,
    }


def build_help(db_path):
    con = sqlite3.connect(db_path)

    ac = cols(con, "help_articles")
    a_id    = pick(ac, ["id", "article_id"])
    a_title = pick(ac, ["title", "name", "heading"])
    if not a_id:
        sys.exit(f"help_articles: не нашёл id. Колонки: {ac}")

    art = {}
    sql = f"SELECT {a_id}" + (f", {a_title}" if a_title else "") + " FROM help_articles"
    for r in con.execute(sql):
        art[r[0]] = {"id": r[0], "title": r[1] if a_title else None}
    print(f"help_articles: {len(art):>7} статей", file=sys.stderr)

    # help_links: article -> object (по схеме from_path / to_object_full_name)
    links = []
    try:
        lc = cols(con, "help_links")
        l_from = pick(lc, ["from_path"])
        l_to   = pick(lc, ["to_object_full_name"])
        l_kind = pick(lc, ["link_kind", "link_type", "kind"])
        l_href = pick(lc, ["href"])
        if not (l_from and l_to):
            print(f"help_links: колонки не распознаны ({lc}) — пропущено", file=sys.stderr)
        else:
            sel = (f"SELECT {l_from}, {l_to}"
                   + (f", {l_kind}" if l_kind else "")
                   + (f", {l_href}" if l_href else "")
                   + " FROM help_links")
            for r in con.execute(sel):
                links.append({
                    "article_path": r[0],
                    "object_full_name": r[1],
                    "link_kind": r[2] if l_kind else None,
                    "href": r[3] if l_href else None,
                })
            print(f"help_links:    {len(links):>7} связей (article->object)",
                  file=sys.stderr)
    except sqlite3.OperationalError as e:
        print(f"help_links: {e} — пропущено", file=sys.stderr)

    con.close()
    return {
        "source": "help.db",
        "stats": {"nodes": len(art), "links": len(links)},
        "nodes": list(art.values()),
        "links": links,
    }


def main():
    root      = Path(__file__).resolve().parent.parent
    struct_db = root / "struct" / "data" / "struct.db"
    help_db   = root / "help"   / "data" / "help.db"
    out       = Path(__file__).resolve().parent / "schema_graph.json"

    if not struct_db.exists():
        sys.exit(f"не найдено: {struct_db}")
    if not help_db.exists():
        sys.exit(f"не найдено: {help_db}")

    result = {"struct": build_struct(str(struct_db))}
    result["help"] = build_help(str(help_db))

    out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\nзаписано: {out}", file=sys.stderr)


if __name__ == "__main__":
    main()