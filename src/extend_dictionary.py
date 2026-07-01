#!/usr/bin/env python3
"""
Extend the exercise dictionary with names found in the pre-2024 calendar tabs.

Runs each historical exercise name through the SAME classifier used to bootstrap
the dictionary, then appends new canonical variants (status=auto-historical) so
the historical parser can resolve them. Merge-safe: never overwrites curated rows
and skips names already present (as a display name or alias).

Non-exercise / metcon markers (AMRAP, "For Time", "3 rounds", PRP...) are
filtered out, and weight annotations ("KB Swings @ 45") are stripped from names.

Names it can't classify to a movement are added with goal_group=REVIEW so they
still resolve, but are clearly flagged for you to curate.
"""
import csv, os, sys, re
from collections import Counter
import openpyxl
import importlib.util

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
spec = importlib.util.spec_from_file_location("bd", os.path.join(ROOT, "src", "build_exercise_dictionary.py"))
bd = importlib.util.module_from_spec(spec); spec.loader.exec_module(bd)

OUT = os.path.join(ROOT, "data", "exercises.csv")
TRAINING_DIR = os.path.dirname(ROOT)
DAYS = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
JUNK = re.compile(r"^(for time|for|amrap|e?\d*mom|\d+\s*rounds?|rounds?|prp|prp recovery|"
                  r"crossfit workout|chipper|wod|circuit|complex|metcon|tabata|for reps|"
                  r"partner wod|hero wod|buy in|cash out|emom)\b", re.I)
CARDIO_KW = re.compile(r"\b(run|jog|bike|cycl|swim|yoga|hike|ski|rowing|row erg|erg|elliptical|treadmill|stationary)\b", re.I)

HIST_FILES = [
    "Previous Training Logs/2023 Training Plan.xlsx",
    "Previous Training Logs/2021 to 2022 Training Plan.xlsx",
]


def clean_name(name):
    n = name.strip()
    n = re.sub(r"\s*@.*$", "", n)               # drop "@ 45", "@ 45s each side"
    n = re.sub(r"\s*\(.*?\)\s*", " ", n)         # drop parentheticals
    n = re.sub(r"\s+", " ", n).strip(" :-")
    return n


def collect_names():
    counts = Counter()
    for f in HIST_FILES:
        path = os.path.join(TRAINING_DIR, f)
        if not os.path.exists(path):
            continue
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            hr = hdr = None
            for ri in range(min(6, len(rows))):
                cells = [str(c).strip().lower() if c else "" for c in rows[ri]]
                if any("monday" in c for c in cells) and any("sets" in c or "weight" in c for c in cells):
                    hr, hdr = ri, cells; break
            if hr is None:
                continue
            reps_cols = [ci for ci, h in enumerate(hdr) if any(d in h for d in DAYS) and "weight" not in h]
            for ri in range(hr + 1, len(rows)):
                for ci in reps_cols:
                    v = rows[ri][ci] if ci < len(rows[ri]) else None
                    if not v or not isinstance(v, str):
                        continue
                    name = clean_name(v.split(":")[0])
                    if not name or JUNK.match(name) or CARDIO_KW.search(name):
                        continue
                    if len(name) < 2 or not re.search(r"[a-zA-Z]", name):
                        continue
                    counts[name] += 1
        wb.close()
    return counts


def main():
    counts = collect_names()
    existing_by_key, _ = bd.load_existing()
    rows = list(csv.DictReader(open(OUT)))
    cols = list(rows[0].keys())
    added = 0
    for name, c in counts.most_common():
        key = bd.norm_key(name)
        if key in existing_by_key:
            continue
        group, movement = bd.classify(name, None)
        attrs = bd.parse_attributes(name)
        row = {c_: "" for c_ in cols}
        row.update({
            "exercise_id": bd.slug(name), "display_name": name,
            "goal_group": group, "movement": movement,
            "bar": attrs.get("bar",""), "footwear": attrs.get("footwear",""),
            "grip": attrs.get("grip",""), "box_height_in": attrs.get("box_height_in",""),
            "deficit_in": attrs.get("deficit_in",""), "pause": attrs.get("pause",""),
            "tempo": attrs.get("tempo",""), "feet_up": attrs.get("feet_up",""),
            "unilateral": attrs.get("unilateral",""), "from_pins": attrs.get("from_pins",""),
            "is_competition": "", "log_count": c, "aliases": "",
            "status": "review" if group == "REVIEW" else "auto-historical", "notes": "",
        })
        rows.append(row); existing_by_key[key] = row; added += 1
    rows.sort(key=lambda r: (r["goal_group"], r["movement"], -int(r.get("log_count") or 0)))
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    review = sum(1 for r in rows if r["status"] == "review")
    print(f"historical exercise names seen : {len(counts)}")
    print(f"added to dictionary            : {added}")
    print(f"flagged REVIEW (movement unknown): {review}")
    print(f"dictionary now                 : {len(rows)} variants")


if __name__ == "__main__":
    main()
