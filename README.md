# Training Tool

A git-backed system that turns Evan's spreadsheet training workflow into
queryable data — without changing how he programs or logs.

**The core idea:** one canonical long-format table of sets is the single source
of truth. Program grids (built in Excel), external templates, and dashboards are
all *adapters* around it. You keep logging in the program grid you already
follow; a parser syncs it into the canonical store. No more double entry.

## Status

Phase 0 in progress — canonical data model + editable exercise dictionary.

- [x] Extract all historical exercise names (199 raw names, ~1,500 sets, 2021–2026)
- [x] Canonical schema + 3-level exercise taxonomy — `schema/DATA_MODEL.md`
- [x] Editable exercise dictionary — `data/exercises.csv` (192 variants)
- [x] Name resolver + similarity engine — `src/trainlog/dictionary.py`
- [x] Migrate tidy-log history into canonical `sets` — `src/migrate_logs.py`
      (1,536 sets, 316 sessions, 2024-09 → 2025-08, 100% resolved)
- [x] Standardized authoring template — `templates/Program_Template.xlsx`
- [x] Template parser — `src/parse_template.py` (plan vs actual, done-flag logic)
- [x] Historical grid parser — `src/parse_historical.py` + `src/extend_dictionary.py`
      (~2,095 set-rows, 2021-04 → 2023-07, 97% resolved; low-confidence rows tagged)
- [x] DB weight convention fixed (historical two-DB lifts doubled to total)
- [x] Second-pass classifier + non-exercise drop — `src/reclassify_dictionary.py`
      (REVIEW down from 169 to 85; only ~3 have real usage)
- [x] Curation surface — `data/Curate_Exercises.xlsx` + `src/build_review_workbook.py`
      + `src/apply_curation.py` (edit in Excel, merge back, marks rows curated)
- [x] WOD library model — `workouts` / `workout_components` / `workout_results`
      seeded from Standards tab (Murph, Helen, WODs A–H, Modified Murph)
- [ ] Optional: quick curation pass on the ~10 meaningful REVIEW/auto rows
- [ ] Fold historical `sets` into main store (deferred until curated)
- [x] Analytics layer — `src/analytics.py` (monthly/weekly volume, e1RM trends,
      goal progress vs Standards, same-lift comparison via similarity engine) →
      `data/Training_Analytics.xlsx`; `--include-historical` for full YoY range
- [x] Program generator — `src/programs.py` (5/3/1, Madcow, hypertrophy) +
      `src/generate_program.py` → filled template that round-trips through the parser
- [x] Live analytics dashboard — `src/build_dashboard.py` → `data/Dashboard.html`
      (Chart.js: goal progress, monthly volume, e1RM trends; re-run to refresh)
- [ ] Metcon result extraction from historical logs (populate workout_results)
- [ ] External template importers (Calgary Barbell, Nuckols, LiftVault)
- [ ] Program generator
- [ ] External template importers (Calgary Barbell, Nuckols, LiftVault)

## Layout

```
data/          canonical data as git-diffable CSV/Parquet (source of truth)
  exercises.csv    the editable exercise dictionary  ← hand-owned
schema/        DATA_MODEL.md (read this first) + schema.sql
src/
  build_exercise_dictionary.py   bootstrap/refresh the dictionary (merge-safe)
  trainlog/                      the Python package (dictionary.py, ...)
notebooks/     analysis notebooks
tests/
```

## The exercise dictionary

`data/exercises.csv` is the heart of the system and is meant to be **edited by
hand**. It maps every raw name you've typed to a canonical variant and organizes
variants into a hierarchy — `goal_group` > `movement` > variant — so distinct
lifts stay distinct but roll up to a shared goal. See `schema/DATA_MODEL.md`.

Editing is safe: change a row, then re-run

```
python src/build_exercise_dictionary.py
```

It preserves every field you've edited (matched by id or alias) and only appends
brand-new variants it finds in the logs. Mark a row `status=curated` once you've
confirmed it.

## Working with Claude

All canonical data is plain files in this folder, so analysis is collaborative:
point Claude at `data/` and the schema and ask questions directly.
