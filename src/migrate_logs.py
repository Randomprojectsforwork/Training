#!/usr/bin/env python3
"""
Migrate all historical Training Log-style tabs into the canonical store.

Reads every workbook's log tabs (any tab whose header row contains Exercise +
Category/Pri-Acc), resolves each raw exercise name to a canonical exercise_id via
the dictionary, computes est_1rm and volume, and writes:

    data/sessions.csv   one row per (date, block)
    data/sets.csv       one row per logged set-group  <- canonical source of truth

Then loads everything into a fresh SQLite db for querying (kept off the
cloud-synced folder; override location with TRAINLOG_DB).

Idempotent: rebuilds the CSVs from scratch each run. Unresolved names are
reported so they can be added to the dictionary.
"""
import csv, os, sys, sqlite3, datetime as dt
from collections import Counter
import openpyxl

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
SCHEMA_DIR = os.path.join(ROOT, "schema")
TRAINING_DIR = os.environ.get("TT_TRAINING") or os.path.dirname(ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
from trainlog.dictionary import Dictionary

DICT = Dictionary.load(os.path.join(DATA_DIR, "exercises.csv"))

SOURCES = [
    "2026 Training Plan.xlsx",
    "Previous Training Logs/2023 Training Plan.xlsx",
    "Previous Training Logs/2021 to 2022 Training Plan.xlsx",
]

STRENGTH_GROUPS = {"Squat", "Bench", "Deadlift", "UB Pull"}
HEADER_ALIASES = {
    "week": "week", "date": "date", "category": "category",
    "pri/acc": "pri_acc", "exercise": "exercise", "sets": "sets",
    "reps": "reps", "weight": "weight", "intensity": "intensity",
    "rpe": "rpe", "rest (min)": "rest_min", "rest": "rest_min",
    "volume": "volume", "notes": "notes",
}


def num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def epley_1rm(weight, reps):
    if weight and reps and reps > 0:
        return round(weight * (1 + reps / 30.0), 1)
    return None


def parse_date(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, str) and v.strip():
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
            try:
                return dt.datetime.strptime(v.strip()[:10], fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def scan_tab(ws, block):
    rows = list(ws.iter_rows(values_only=True))
    for hi, row in enumerate(rows):
        cells = [str(c).strip().lower() if c is not None else "" for c in row]
        if "exercise" in cells and ("category" in cells or "pri/acc" in cells):
            colmap = {}
            for ci, name in enumerate(cells):
                if name in HEADER_ALIASES:
                    colmap[HEADER_ALIASES[name]] = ci
            last_date = None
            for r in rows[hi + 1:]:
                get = lambda k: r[colmap[k]] if k in colmap and colmap[k] < len(r) else None
                ex = get("exercise")
                if not (ex and isinstance(ex, str) and ex.strip()):
                    continue
                d = parse_date(get("date")) or last_date
                last_date = d
                yield {
                    "block": block,
                    "week": num(get("week")),
                    "date": d,
                    "category": (str(get("category")).strip() if get("category") else None),
                    "pri_acc": (str(get("pri_acc")).strip() if get("pri_acc") else None),
                    "raw_name": ex.strip(),
                    "sets": num(get("sets")) or 1,
                    "reps": num(get("reps")),
                    "weight": num(get("weight")),
                    "intensity": num(get("intensity")),
                    "rpe": num(get("rpe")),
                    "rest_min": num(get("rest_min")),
                    "volume": num(get("volume")),
                    "notes": (str(get("notes")).strip() if get("notes") else None),
                }
            return


def migrate():
    raw_rows = []
    for src in SOURCES:
        path = os.path.join(TRAINING_DIR, src)
        if not os.path.exists(path):
            print(f"  (skip, not found) {src}")
            continue
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            block = f"{os.path.basename(src).replace('.xlsx','')} :: {ws.title}"
            for row in scan_tab(ws, block):
                raw_rows.append(row)
        wb.close()

    sessions = {}
    sets_out = []
    unresolved = Counter()
    per_ex_index = Counter()
    for r in raw_rows:
        if not r["date"]:
            continue
        skey = (r["date"], r["block"])
        if skey not in sessions:
            sessions[skey] = {
                "session_id": len(sessions) + 1,
                "date": r["date"], "block": r["block"],
                "week": r["week"], "day_label": None,
                "bodyweight": None, "sleep_hours": None, "notes": None,
            }
        sid = sessions[skey]["session_id"]
        ex_id = DICT.resolve(r["raw_name"])
        if ex_id is None:
            unresolved[r["raw_name"]] += 1
        group = DICT.by_id[ex_id].goal_group if ex_id else (r["category"] or "")
        ikey = (sid, ex_id or r["raw_name"])
        per_ex_index[ikey] += 1

        weight, reps, sets_ = r["weight"], r["reps"], r["sets"]
        volume = r["volume"]
        if volume is None and weight and reps:
            volume = round(sets_ * reps * weight, 1)
        est = epley_1rm(weight, reps) if group in STRENGTH_GROUPS else None
        unit = "lb"
        if group == "Endurance":
            unit = "min"
            weight = None
        sets_out.append({
            "set_id": len(sets_out) + 1,
            "session_id": sid,
            "date": r["date"],
            "exercise_id": ex_id or "",
            "raw_name": r["raw_name"],
            "goal_group": group,
            "pri_acc": r["pri_acc"] or "",
            "set_index": per_ex_index[ikey],
            "sets": sets_,
            "reps": reps if reps is not None else "",
            "weight": weight if weight is not None else "",
            "intensity": r["intensity"] if r["intensity"] is not None else "",
            "rpe": r["rpe"] if r["rpe"] is not None else "",
            "rest_min": r["rest_min"] if r["rest_min"] is not None else "",
            "volume": volume if volume is not None else "",
            "unit": unit,
            "est_1rm": est if est is not None else "",
            "planned_reps": "", "planned_weight": "", "planned_intensity": "",
            "is_planned_only": 0,
            "notes": r["notes"] or "",
        })

    ses_cols = ["session_id","date","block","week","day_label","bodyweight","sleep_hours","notes"]
    with open(os.path.join(DATA_DIR, "sessions.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ses_cols); w.writeheader()
        for s in sorted(sessions.values(), key=lambda x: x["date"]):
            w.writerow({k: (s[k] if s[k] is not None else "") for k in ses_cols})

    set_cols = ["set_id","session_id","date","exercise_id","raw_name","goal_group",
                "pri_acc","set_index","sets","reps","weight","intensity","rpe",
                "rest_min","volume","unit","est_1rm","planned_reps","planned_weight",
                "planned_intensity","is_planned_only","notes"]
    with open(os.path.join(DATA_DIR, "sets.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=set_cols); w.writeheader(); w.writerows(sets_out)

    return sessions, sets_out, unresolved


def load_sqlite(sessions, sets_out):
    dbp = os.environ.get("TRAINLOG_DB") or os.path.join(
        os.environ.get("TMPDIR", "/tmp"), "trainlog.db")
    if os.path.exists(dbp):
        os.remove(dbp)
    con = sqlite3.connect(dbp)
    con.executescript(open(os.path.join(SCHEMA_DIR, "schema.sql")).read())
    with open(os.path.join(DATA_DIR, "exercises.csv")) as f:
        for r in csv.DictReader(f):
            def b(x): return 1 if str(r.get(x, "")).lower() in ("yes", "1", "true") else 0
            con.execute("""INSERT INTO exercises(exercise_id,display_name,goal_group,movement,
                bar,footwear,grip,box_height_in,deficit_in,pause,tempo,feet_up,unilateral,
                from_pins,is_competition,status,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (r["exercise_id"], r["display_name"], r["goal_group"], r["movement"],
                 r["bar"], r["footwear"], r["grip"],
                 num(r["box_height_in"]), num(r["deficit_in"]), b("pause"), b("tempo"),
                 b("feet_up"), b("unilateral"), b("from_pins"), b("is_competition"),
                 r["status"], r["notes"]))
    for s in sessions.values():
        con.execute("INSERT INTO sessions(session_id,date,block,week,day_label,bodyweight,sleep_hours,notes) VALUES (?,?,?,?,?,?,?,?)",
            (s["session_id"], s["date"], s["block"], s["week"], s["day_label"], s["bodyweight"], s["sleep_hours"], s["notes"]))
    for st in sets_out:
        con.execute("""INSERT INTO sets(set_id,session_id,date,exercise_id,raw_name,pri_acc,
            set_index,sets,reps,weight,intensity,rpe,rest_min,volume,unit,est_1rm,
            planned_reps,planned_weight,planned_intensity,is_planned_only,notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (st["set_id"], st["session_id"], st["date"], st["exercise_id"] or None, st["raw_name"],
             st["pri_acc"], st["set_index"], num(st["sets"]), num(st["reps"]), num(st["weight"]),
             num(st["intensity"]), num(st["rpe"]), num(st["rest_min"]), num(st["volume"]), st["unit"],
             num(st["est_1rm"]), None, None, None, st["is_planned_only"], st["notes"]))
    con.commit()
    con.close()
    return dbp


if __name__ == "__main__":
    print("Migrating logs...")
    sessions, sets_out, unresolved = migrate()
    dbp = load_sqlite(sessions, sets_out)
    print(f"\n  sessions: {len(sessions)}")
    print(f"  sets    : {len(sets_out)}")
    resolved = sum(1 for s in sets_out if s["exercise_id"])
    print(f"  resolved to dictionary: {resolved}/{len(sets_out)} ({100*resolved/len(sets_out):.0f}%)")
    dates = sorted(s["date"] for s in sets_out if s["date"])
    if dates:
        print(f"  date range: {dates[0]} -> {dates[-1]}")
    if unresolved:
        print(f"\n  UNRESOLVED names ({len(unresolved)}): add these to the dictionary")
        for n, c in unresolved.most_common():
            print(f"     {c:3d}  {n}")
    else:
        print("\n  All names resolved to the dictionary.")
    print(f"\n  SQLite built at {dbp}")
