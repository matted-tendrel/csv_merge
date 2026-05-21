# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Pipeline

A 4-stage ETL that turns Peruvian MINEDU enrollment dumps (one CSV per semester, ~6.7 GB merged, ~17 M rows) into a normalized Postgres/Supabase database. Each stage reads from the previous stage's output directory and writes a single overwriteable output.

```
csvs/*.csv  ──filter.py──▶  matriculas_filtered.csv   (optional: keep only specific universities)
csvs/*.csv  ──merge.py───▶  matriculas_merged.csv     (concatenate all semesters)
            ──organize.py─▶ tables/*.csv              (dimensions + aggregated stats, streamed)
            ──normalize.py▶ tables_clean/*.csv        (sentinels, zero-padding, NULL fixes)
            ──schema.sql──▶ Postgres `matriculas` schema (\copy from tables_clean/)
```

Run the stages in order:

```bash
.venv/bin/python merge.py        # csvs/ → matriculas_merged.csv
.venv/bin/python organize.py     # matriculas_merged.csv → tables/
.venv/bin/python normalize.py    # tables/ → tables_clean/
psql "<connection-string>" -f schema.sql   # tables_clean/ → matriculas schema
```

`filter.py` is a separate, optional path for shrinking a single semester to a whitelist of universities (edit the `UNIVERSITIES` dict in the file). It is not part of the merge → organize → normalize flow.

There are no tests, no linter config, and no build step. The only deps are pandas + Python 3 (`.venv/`).

## Architecture invariants

These constraints are shared across all scripts and must be preserved:

- **Read-only inputs, single overwriteable output.** Every script opens its input read-only and writes one file (or directory) that fully replaces the previous run. There is no incremental/partial mode.
- **Fail-fast on parse errors.** All `pd.read_csv` calls use `on_bad_lines="error"`, `engine="c"`, `dtype=str`, `keep_default_na=False`, `na_values=[""]`. Errors print a clear message and `sys.exit(1)` — do not soften this to "skip bad rows".
- **Everything is loaded as string.** Empty string → NaN, NaN → empty cell on output (`na_rep=""`). Type coercion only happens at the Postgres boundary (`schema.sql`).
- **Source encoding is `cp1252`, output is `utf-8`.** Source files use pipe (`|`) separators; outputs use comma. Don't reuse the input separator for outputs.
- **Streaming, not all-in-RAM.** `filter.py` and `organize.py` stream with `chunksize=200_000`. Accumulators in `organize.py` (`merge_dim`, `merge_agg`) dedupe / re-aggregate after each chunk so memory stays bounded — preserve that pattern when adding new stats.

## Schema model (read before changing organize.py or schema.sql)

The dimensional model encodes a non-obvious property of the source data: **`CODIGO_LOCAL` and `CODIGO_SIU_PROGRAMA` are per-university, not globally unique.** Composite primary keys reflect this:

- `universities` PK: `codigo_inei`
- `campuses` PK: `(codigo_inei, codigo_local)`
- `programs` PK: `(codigo_inei, codigo_siu_programa)`
- `career_groups_broad` / `career_groups_narrow`: MINEDU taxonomy, university-independent
- `periods` PK: `periodo_estandarizado`

Stats tables come in two flavors:
- **Composite-PK stats** where every key column is non-null (`stats_enrollment_by_uni_period`, `..._by_program_period`, `..._by_career_group_period`, `..._demographics_by_uni_period`).
- **Surrogate-PK stats with `UNIQUE NULLS NOT DISTINCT`** for cases where a dimension column can legitimately be unknown — `nacionalidad`, `cert_gravedad`, `departamento_nacimiento`. This requires Postgres 15+ (Supabase is fine). Do not "fix" these by adding `NOT NULL` and dropping the unknown rows.

`normalize.py` exists specifically to make the strict FKs in `schema.sql` loadable:
- Inserts sentinel rows `('00', 'Sin clasificar')` and `('000', 'Sin clasificar')` into the two career-group dimensions, then backfills NULL group codes in `programs` and `stats_enrollment_by_career_group_period` to point at the sentinels (and re-aggregates the stats).
- Zero-pads `CODIGO_UBIGEO_INEI_LOCAL` to 6 characters.

If you change a dimension's primary key, you must update every FK in `schema.sql` and the `merge_dim` keys in `organize.py` together — they are not independently consistent.

## Supabase loading

`schema.sql` ends with `\copy` statements that only work via `psql` (client-side meta-command). They do **not** run from the Supabase SQL Editor. Two options:

- **psql against Supabase:** run from `/Users/matias/Tendrel/csv_merge/` so the relative `tables_clean/` paths resolve. Use the connection string from Supabase → Project Settings → Database.
- **SQL Editor:** strip the `\copy` block, run the DDL, then upload each `tables_clean/*.csv` via the Table Editor's "Import data".

## Coding conventions specific to this repo

- Spanish column names (`CODIGO_INEI`, `NOMBRE_ENTIDAD`, `PERIODO_ESTANDARIZADO`, …) come from the source data; keep them verbatim in Python and lowercase them in `schema.sql`. Don't translate.
- Each script has a top-level `# ---------- CONFIG ----------` block with paths and tunables. Users edit these directly rather than passing CLI args — preserve that pattern when adding new scripts.
- `EXPECTED_COLUMNS` in `merge.py` is the authoritative schema for the raw input. If MINEDU changes their column order, update this list — the strict equality check in `validate_schema` is intentional.
