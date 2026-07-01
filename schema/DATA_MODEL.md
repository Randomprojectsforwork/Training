# Data model

The whole system rests on **one canonical table of sets** (`sets`) as the single
source of truth. Program grids, external templates, and dashboards are all
adapters that read from or write to it. This is what kills double entry: you log
once (in a program grid), a parser writes canonical `sets` rows, and every
analysis reads from there.

There are three canonical tables plus a few lookups:

```
exercises  ── dictionary / taxonomy (editable CSV, hand-owned)
sessions   ── one row per workout-day
sets       ── one row per performed (or planned) set  ← source of truth
goals      ── concrete targets to track progress against
```

Canonical data is stored two ways on purpose:

- **CSV / Parquet in git** — human-diffable, so every edit to your history or
  dictionary shows up in `git diff`. This is the durable source of truth.
- **SQLite** (`trainlog.db`, git-ignored, rebuilt from the CSVs) — for fast
  querying and joins in analysis. Never hand-edited; always regenerated.

---

## `exercises` — the dictionary (see `data/exercises.csv`)

The dictionary is deliberately a flat, editable CSV so you can open it, fix a
misclassification, add a new lift, or merge two spellings, then rebuild. It
encodes a **three-level hierarchy** so distinct lifts stay distinct for
like-for-like comparison but still roll up to a shared goal:

| level | column | example | purpose |
|-------|--------|---------|---------|
| 1 | `goal_group` | `Squat` | what goal it advances — **rolls up** for volume & goal tracking |
| 2 | `movement` | `Box Squat` | the base lift — near-identical variants share this |
| 3 | the row itself | `14in PL Box Squat` | the specific lift you actually performed |

Everything that distinguishes variants *within* a movement is an **attribute
column**, not a separate movement:

`bar` · `footwear` · `grip` · `box_height_in` · `deficit_in` · `pause` ·
`tempo` · `feet_up` · `unilateral` · `from_pins` · `is_competition`

So the three squats you named model like this:

| display_name | goal_group | movement | box_height_in | footwear |
|---|---|---|---|---|
| 16in PL Box Squat | Squat | Box Squat | 16 | |
| 14in PL Box Squat | Squat | Box Squat | 14 | |
| PL Squat (oly shoes) | Squat | Competition Squat | | oly-shoes |

- 16in vs 14in box squat → **same movement**, differ only by `box_height_in`
  → analytics flags them "very similar".
- PL Squat in oly shoes → **same goal_group, different movement** → "same goal,
  different lift".
- All three → sum into the **Squat** goal roll-up.

Other columns:

- `exercise_id` — stable slug, the foreign key used by `sets`.
- `aliases` — `|`-separated list of every raw spelling seen in your logs
  (`Treadmill Wak`, `Chinups`, `BB Curl`/`BB Curls`…). The resolver maps any of
  these to this row, case/spacing/punctuation-insensitive.
- `log_count` — how many historical sets used this variant (helps you prioritize
  which rows are worth curating).
- `status` — `auto` (machine-classified, review when convenient) or `curated`
  (you've confirmed it). Set it to `curated` and the rebuild will never touch
  that row's classification again.
- `notes` — free text.

**Editing workflow:** edit `exercises.csv` directly. Re-running
`build_exercise_dictionary.py` is *merge-safe* — it preserves every row you've
touched (matched by `exercise_id` or any alias) and only appends genuinely new
variants it finds in the logs. You never lose an edit.

---

## `sessions` — one row per workout-day

| column | type | notes |
|---|---|---|
| `session_id` | int PK | |
| `date` | date | |
| `block` | text | program/block name, e.g. `2 week 5 3 1 block` |
| `week` | int | week within the block |
| `day_label` | text | e.g. `Squat + Bench` (from your Notes weekly template) |
| `bodyweight` | real | optional |
| `sleep_hours` | real | optional, links to your sleep log |
| `notes` | text | |

## `sets` — the source of truth (one row per set)

Mirrors your existing `Training Log` columns so migration is loss-less, plus
`planned_*` fields so plan-vs-actual is preserved instead of overwritten.

| column | type | notes |
|---|---|---|
| `set_id` | int PK | |
| `session_id` | int FK → sessions | |
| `date` | date | denormalized for fast filtering |
| `exercise_id` | text FK → exercises | canonical; resolved from raw name at ingest |
| `raw_name` | text | exactly what you typed, kept for audit |
| `pri_acc` | text | `Primary` / `Accessory` |
| `set_index` | int | ordinal of that exercise within the session (1st, 2nd…) |
| `sets` | real | # of sets this row represents; your log groups accessories as "3×6" in one row, so this defaults to 1 for top sets and holds 3 for such rows. `volume = sets × reps × weight`. |
| `reps` | real | actual reps (or duration for cardio, per unit) |
| `weight` | real | actual load; DB entries use total weight (your convention) |
| `intensity` | real | fraction of training max, if known |
| `rpe` | real | |
| `rest_min` | real | |
| `volume` | real | reps × weight (or your existing volume convention) |
| `unit` | text | `lb` (default), `mi`, `min`, `rounds`, `bw` for cardio/bw work |
| `est_1rm` | real | computed at load time (Epley), null for non-strength |
| `planned_reps` | real | from the program grid, if this set was programmed |
| `planned_weight` | real | " |
| `planned_intensity` | real | " |
| `is_planned_only` | bool | true = programmed but not yet performed |
| `notes` | text | |

`weight`/`volume` follow your existing rule: **DB lifts record total weight**
(90 when using 45s) so volume math stays consistent.

## `goals` — concrete targets (seed from your `Standards` tab)

| column | notes |
|---|---|
| `goal_id` | slug |
| `title` | e.g. `Deadlift 6@365` |
| `goal_group` / `movement` / `exercise_id` | what it maps to (any level) |
| `metric` | `est_1rm`, `rep_max`, `time`, `volume`, `distance` |
| `target_value` | e.g. `435` (implied 1RM) or `3000` (seconds for Murph) |
| `direction` | `>=` or `<=` |
| `target_date` | optional |
| `status` | `active` / `hit` / `retired` |

---

## WOD library (metcons / conditioning)

CrossFit-style workouts are modeled separately from strength `sets`, because the
unit you compare over time is the **named workout**, not its individual movements
("KB Swings @45" only matters as part of Helen or a modified Murph). Three tables
(`data/workouts.csv`, `workout_components.csv`, `workout_results.csv`):

- **`workouts`** — the library: one row per named, repeatable workout. Benchmarks
  (Murph, Helen), scaled WODs (A–H), and your own personal ones all live here. A
  variant points at its parent via `scaling_of` (Modified Murph → Murph), so a
  benchmark and its scalings compare as a family.
- **`workout_components`** — the ordered movements in a workout, linked to the
  exercise dictionary where a canonical match exists (so movements are reusable
  building blocks). Reps / load / distance / calories per component.
- **`workout_results`** — dated performances: the thing you actually track over
  time (time, rounds+reps, or load), with a free-text `scaling_note`
  ("20lb vest, walked the runs").

A **session can hold both** strength `sets` and `workout_results` — a WOD tacked
onto the end of a lifting day links to the same `session_id`. Pure metcon days
have only `workout_results`. To add a workout you've done that isn't in the
library yet, add a row to `workouts.csv` (+ its components) and log the result —
that's how the personal WOD library grows.

## How the "compare to a similar lift a year ago" query works

Given a set you did this week, the analytics layer ranks historical sets by a
**similarity score** computed from the taxonomy (see `src/trainlog/dictionary.py`):

1. same `exercise_id` → identical (score 1.0)
2. else same `movement`, then penalize by attribute distance
   (box height delta, different bar, added/removed pause, etc.)
3. else same `goal_group` → "related, same goal" (score ~0.4)
4. else unrelated

So "how does today's 14in box squat compare to a year ago" first looks for other
14in box squats, then any box squat (noting the height difference), then any
squat — exactly the roll-up you asked for.
