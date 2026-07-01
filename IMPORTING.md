# Importing your own program builds

You don't have to use the generated template — you can build a program from
scratch however you like and pull it in, as long as the sheet uses a few
labelled columns. The parser keys off the **header labels**, so column order and
position don't matter, extra columns are ignored, and the sheet can be named
anything (it uses a sheet called `Program` if present, otherwise the first sheet).

## The contract

Put a header row anywhere in the first ~40 rows containing at least:

| column        | required | meaning |
|---------------|----------|---------|
| `Exercise`    | yes      | exercise name (resolved against the dictionary) |
| `Week`        | yes      | week number (fills down until it changes) |
| `Date`        | yes      | date (fills down); can be blank for a pure plan |
| `Day`         | no       | day label, e.g. "Squat + Bench" |
| `Sets`        | no       | # of sets this row represents (default 1) |
| `Plan Reps`   | no       | planned reps ("5", "5+", "8-12"…) |
| `TM Lift` + `Plan Int%` | no | if present, load computes from your Training-Max table |
| `Plan Load`   | no       | explicit planned load (use instead of TM Lift/Int%) |
| `Act Reps` / `Act Load` / `RPE` | no | what you actually did |
| `Done`        | no       | `x` = completed (uses the Actual columns); blank = planned-only |
| `Notes`       | no       | free text |

Loads can come **either** from a training-max table (`TM Lift` + `Plan Int%`,
computed) **or** as explicit `Plan Load` values — mix freely per row.

## How to bring one in

```
TT_ROOT=<project> python src/parse_template.py your_build.xlsx --out data/sets_from_yours.csv
```

It reports how many rows parsed, completed vs planned-only, and any exercise
names it couldn't resolve. Unknown names are **flagged, not dropped** — add them
to `data/exercises.csv` (or via `Curate_Exercises.xlsx`) and re-run, and they'll
resolve. (Verified: a from-scratch sheet with a custom name, reordered columns,
explicit loads, and an extra column parses correctly; an unknown "Comp Bench" was
flagged for adding as an alias of the competition bench.)

## Totally freeform layouts

If you build in a layout that doesn't fit the labelled-column contract at all
(like your classic weekly-calendar grids), that's fine too — upload it and Claude
will either map it once or add a small adapter (the same approach as
`src/parse_historical.py`). If it's a format you'll reuse, we templatize it so
future builds of that shape import automatically.
