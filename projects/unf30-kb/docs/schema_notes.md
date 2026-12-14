# Schema notes — unf30-kb

**Срез:** 16909 objects, дата: 2026-11-17.
**Пересборка:** при перезаливке struct.db сверь `SELECT COUNT(*) FROM objects` с числом выше. Расхождение → перепроверь этот файл и `queries/queries.sql`.

## struct.db — ключевые таблицы

### objects (16909 строк)
- `id` INTEGER PK
- `kind` TEXT — Document, Catalog, Register, Report, ...
- `full_name` TEXT — «Документ.ЗаказПоставщику»
- `name`, `synonym`, `comment`, `subsystem`, `subsystem_path`
- Специфичные: `register_kind`, `periodicity`, `write_mode`, `conduction`

### attributes
- `id`, `object_id` → objects.id
- `name`, `synonym`, `comment`, `role`, `tabular_section`
- `check_fill`, `length`, `precision`, `string_length`

### object_links (3627 рёбер, 3611 резолвнуто = 99,6%)
- `from_object_id` → objects.id
- `to_object_id` → objects.id (nullable)
- `to_full_name` TEXT (fallback, если to_object_id NULL)
- `link_type` TEXT
- Граф полный — эвристики не нужны, минимизация стоимости запросов корректна

### movements (1602 рёбер)
- `document_id` → objects.id
- `register_full_name` TEXT
- `register_kind`, `register_name`

### objects_fts (FTS5)
- Колонки: `full_name`, `name`, `synonym`, `comment`
- **Без морфологии**: «резервировать» ≠ «резервирование» — перебирай словоформы
- Спецсимволы (`-`) ломают MATCH → санитизация в `core/kb_core.py::_sanitize_fts`

## help.db — ключевые таблицы

### help_articles (1487 строк)
- `id` INTEGER PK
- `path` TEXT — «Documents/ЗаказПоставщику/Ext/Help/ru.html»
- `title`, `text`, `lang`
- `object_full_name` TEXT — **прямая привязка к объекту** (join через help_links не нужен)
- `ref_kind`, `form_name`
- `sections_json`, `anchors_json`

### help_links (4166 связей)
- `from_path` TEXT
- `href` TEXT
- `link_kind` TEXT
- `to_object_full_name` TEXT — имя объекта метаданных

### help_articles_fts (FTS5)
- Колонки: `title`, `text`
- `rowid` = `help_articles.id` (стандартный FTS5)
- **Без морфологии**: при пустой выдаче — перебор словоформ
- Спецсимволы → санитизация в `kb_core`

## Ловушки проекта

1. **`Документ.ПоступлениеТоваровУслуг` в УНФ НЕ существует** — правильно `Документ.ПриходнаяНакладная`. Типичная ошибка при переносе из УТ/ERP.
2. **Объекты Розницы** — часть объектов в общей справке УНФ/Розница в УНФ отсутствует: `Справочник.НастройкиРМК`, `Справочник.Товары`, эквайринг. `validate.py` их корректно помечает unknown.
3. **Нет `Документ.ЗаказНаряд`** — заказ-наряд это вид операции `Документ.ЗаказПокупателя`.
4. **`Справочник.Товары` отсутствует** — товарный справочник `Справочник.Номенклатура`.
5. **Регистр подотчёта** — `РегистрНакопления.РасчетыСПодотчетниками` (не «РасчетыСПодотчетнымиЛицами»).
6. **Объекты `Удалить_*`** — помечены на удаление, в решениях не использовать.

## Практика

- **Единая точка исполнения** — `kb_core.run_query(queries, name, params)`.
- **FTS-санитизация** — в `kb_core._sanitize_fts`, не в CLI.
- **Кап дайджеста** — 20 строк (`cli/struct_query.py`, `MAX_ROWS_TOTAL`). Флаг `--full` для локального просмотра.
- **Валидация артефакта** — `py cli/validate.py <file> --strict` → exit 1 при unknown.
- **Кириллица** — проверять через `py -c "...open(..., encoding='utf-8')..."`, **не через** `py ... > file` в PS 5.1 (пишет UTF-16 с BOM).