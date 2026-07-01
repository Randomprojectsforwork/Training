#!/usr/bin/env python3
"""
Parse a filled-in Program_Template.xlsx into canonical set rows.

This is the double-entry killer: you author + log in one grid, this reads it into
the same canonical shape as migrate_logs.py. Plan and actual are both preserved.

Rules (the contract documented on the template's "Read me" tab):
  - Week / Date / Day fill down until they change.
  - Each row with an Exercise = one set-group.
  - Done == 'x'  -> completed: actual reps/load/RPE are used, is_planned_only=0.
  - Done blank   -> planned-only: is_planned_only=1, actuals left empty.
  - Exercise resolved to canonical exercise_id via the dictionary; unresolved
    names are reported (add them to data/exercises.csv and rebuild).
  - Plan Load is read from the computed formula value; if absent, recomputed from
    the Training Max table x Plan Int%.

Usage:  TT_ROOT=<project> python parse_template.py <template.xlsx> [--out sets_from_template.csv]
"""
import csv, os, sys, re, datetime as dt
from collections import Counter
import openpyxl

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from trainlog.dictionary import Dictionary

DICT = Dictionary.load(os.path.join(ROOT, "data", "exercises.csv"))
STRENGTH_GROUPS = {"Squat", "Bench", "Deadlift", "UB Pull"}

SET_COLS = ["set_id","session_id","date","exercise_id","raw_name","goal_group",
            "pri_acc","set_index","sets","reps","weight","intensity","rpe",
            "rest_min","volume","unit","est_1rm","planned_reps","planned_weight",
            "planned_intensity","is_planned_only","notes"]


def num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def rep_int(v):
    """Leading integer of a reps value like 5, '5+', 'x' -> 5 / None."""
    if v is None:
        return None
    m = re.match(r"\s*(\d+)", str(v))
    return int(m.group(1)) if m else None


def epley(weight, reps):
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


def read_tm_table(ws):
    """Training maxes live under the 'TRAINING MAXES' label; return {lift: tm}."""
    tms = {}
    for r in range(1, 30):
        for c in range(1, 30):
            if str(ws.cell(r, c).value).strip().upper() == "TRAINING MAXES":
                rr = r + 2
                while ws.cell(rr, c).value:
                    lift = str(ws.cell(rr, c).value).strip()
                    tm = num(ws.cell(rr, c + 1).value)
                    if tm:
                        tms[lift] = tm
                    rr += 1
                return tms
    return tms


def find_header(ws):
    for r in range(1, 40):
        cells = [str(ws.cell(r, c).value).strip().lower() if ws.cell(r, c).value else ""
                 for c in range(1, 20)]
        if "week" in cells and "exercise" in cells and "date" in cells:
            return r, {name: i + 1 for i, name in enumerate(cells) if name}
    raise SystemExit("Could not find the program header row (Week/Date/Exercise).")


def parse(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Program"] if "Program" in wb.sheetnames else wb.worksheets[0]
    block = ws["B2"].value or os.path.basename(path)
    tms = read_tm_table(ws)
    hrow, cmap = find_header(ws)

    def col(name):
        return cmap.get(name)

    rows_out, unresolved = [], Counter()
    per_ex_index, sessions = Counter(), {}
    week = date = day = None
    r = hrow + 1
    while r <= ws.max_row:
        g = lambda name: ws.cell(r, col(name)).value if col(name) else None
        ex = g("exercise")
        if g("week") not in (None, ""):
            week = num(g("week"))
        if parse_date(g("date")):
            date = parse_date(g("date"))
        if g("day") not in (None, ""):
            day = str(g("day")).strip()
        if ex in (None, ""):
            r += 1
            continue

        raw = str(ex).strip()
        ex_id = DICT.resolve(raw)
        if ex_id is None:
            unresolved[raw] += 1
        group = DICT.by_id[ex_id].goal_group if ex_id else ""

        skey = (date, block, day)
        if skey not in sessions:
            sessions[skey] = len(sessions) + 1
        sid = sessions[skey]
        ikey = (sid, ex_id or raw)
        per_ex_index[ikey] += 1

        sets_ = num(g("sets")) or 1
        plan_int = num(g("plan int%"))
        plan_reps = g("plan reps")
        plan_load = num(g("plan load"))
        if plan_load is None and plan_int and tms:
            tmlift = str(g("tm lift") or "").strip()
            if tmlift in tms:
                plan_load = 5 * round(tms[tmlift] * plan_int / 5)
        done = str(g("done") or "").strip().lower() == "x"

        act_reps = rep_int(g("act reps"))
        act_load = num(g("act load"))
        rpe = num(g("rpe"))

        if done:
            reps, weight, planned_only = act_reps, act_load, 0
        else:
            reps, weight, planned_only = None, None, 1

        volume = round(sets_ * reps * weight, 1) if (reps and weight) else None
        est = epley(weight, reps) if (group in STRENGTH_GROUPS and not planned_only) else None
        unit = "min" if group == "Endurance" else "lb"

        rows_out.append({
            "set_id": len(rows_out) + 1, "session_id": sid, "date": date,
            "exercise_id": ex_id or "", "raw_name": raw, "goal_group": group,
            "pri_acc": "", "set_index": per_ex_index[ikey], "sets": sets_,
            "reps": reps if reps is not None else "",
            "weight": weight if weight is not None else "",
            "intensity": plan_int if plan_int is not None else "",
            "rpe": rpe if rpe is not None else "",
            "rest_min": "", "volume": volume if volume is not None else "",
            "unit": unit, "est_1rm": est if est is not None else "",
            "planned_reps": plan_reps if plan_reps not in (None, "") else "",
            "planned_weight": plan_load if plan_load is not None else "",
            "planned_intensity": plan_int if plan_int is not None else "",
            "is_planned_only": planned_only,
            "notes": (str(g("notes")).strip() if g("notes") else ""),
        })
        r += 1
    return block, rows_out, unresolved, len(sessions)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = None
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    if not args:
        print("usage: parse_template.py <template.xlsx> [--out file.csv]"); sys.exit(1)
    block, rows, unresolved, nses = parse(args[0])
    print(f"Block: {block}")
    print(f"  parsed set-rows : {len(rows)}  across {nses} sessions")
    done = sum(1 for x in rows if not x["is_planned_only"])
    print(f"  completed       : {done}")
    print(f"  planned-only    : {len(rows) - done}")
    if unresolved:
        print(f"  UNRESOLVED names ({len(unresolved)}): " +
              ", ".join(f"{n}({c})" for n, c in unresolved.most_common()))
    else:
        print("  all names resolved to the dictionary")
    if out:
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SET_COLS); w.writeheader(); w.writerows(rows)
        print(f"  wrote {out}")
