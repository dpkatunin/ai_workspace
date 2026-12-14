-- name: objects_by_pattern
-- db: struct
-- args: pattern
-- desc: object search by substring in full_name/name/synonym
SELECT id, kind, full_name, synonym, subsystem
FROM objects
WHERE full_name LIKE '%'||:pattern||'%'
   OR name      LIKE '%'||:pattern||'%'
   OR synonym   LIKE '%'||:pattern||'%'
ORDER BY full_name
LIMIT 20;

-- name: objects_by_kind
-- db: struct
-- args: kind
-- desc: all objects of a given kind (Document, Catalog, Register...)
SELECT id, kind, full_name, synonym, subsystem
FROM objects
WHERE kind = :kind
ORDER BY full_name
LIMIT 50;

-- name: attrs_of
-- db: struct
-- args: full_name
-- desc: attributes of an object
SELECT a.name, a.synonym, a.role, a.tabular_section, a.comment
FROM attributes a
JOIN objects o ON o.id = a.object_id
WHERE o.full_name = :full_name
ORDER BY a.tabular_section, a.name
LIMIT 25;

-- name: movements_of
-- db: struct
-- args: full_name
-- desc: document movements by registers
SELECT m.register_full_name, m.register_kind, m.register_name
FROM movements m
JOIN objects o ON o.id = m.document_id
WHERE o.full_name = :full_name
ORDER BY m.register_full_name
LIMIT 50;

-- name: links_of
-- db: struct
-- args: full_name
-- desc: outgoing links of an object
SELECT l.link_type, l.to_full_name
FROM object_links l
JOIN objects o ON o.id = l.from_object_id
WHERE o.full_name = :full_name
ORDER BY l.link_type, l.to_full_name
LIMIT 50;

-- name: writers_of
-- db: struct
-- args: register_full_name
-- desc: documents writing to a register
SELECT DISTINCT o.full_name AS document_full_name
FROM movements m
JOIN objects o ON o.id = m.document_id
WHERE m.register_full_name = :register_full_name
ORDER BY o.full_name
LIMIT 100;

-- name: help_for_object
-- db: help
-- args: full_name
-- desc: help articles attached to an object
SELECT id, title, path, ref_kind, form_name
FROM help_articles
WHERE object_full_name = :full_name
ORDER BY title
LIMIT 10;

-- name: help_search
-- db: help
-- args: query
-- desc: FTS search over help (auto-sanitized in kb_core)
SELECT a.id, a.title, a.path, a.object_full_name,
       snippet(help_articles_fts, 1, '[', ']', '...', 16) AS snippet
FROM help_articles_fts
JOIN help_articles a ON a.id = help_articles_fts.rowid
WHERE help_articles_fts MATCH :query
ORDER BY rank
LIMIT 10;