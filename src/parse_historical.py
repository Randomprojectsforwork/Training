#!/usr/bin/env python3
"""
Parse the pre-2024 weekly-calendar tabs into canonical set rows.

Layout of these tabs:
  - Row 1 (or nearby): headers "Monday (sets/reps)", "Monday (weights)", ... for
    each weekday -> each day is a PAIR of columns (reps-text, weight-text).
  - Week blocks: a cell in col A like "Week 1", with the block's start date in
    col A just below it. Each weekday column = start_date + weekday offset.
  - Under each day, exercises are stacked one per row as free text:
        "Bench: 12, 8, 6, 5"   paired with   "185, 205, 225, 245"
        "OH Press: 5x5"        paired with   "135"
        "Run: 4 miles"         paired with   "39 minutes"

This data is noisy free text, so the parser is best-effort and REPORTS what it
could not parse rather than guessing. Output columns match the canonical `sets`
schema plus `parse_confidence` and `source` so low-confidence rows can be
reviewed or excluded from analysis.

Usage: TT_ROOT=<project> python parse_historical.py <workbook.xlsx> [--out file.csv]
"""
import csv, os, sys, re, datetime as dt
from collections import Counter
import openpyxl

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from trainlog.dictionary import Dictionary

DICT = Dictionary.load(os.path.join(ROOT, "data", "exercises.csv"))
STRENGTH_GROUPS = {"Squat", "Bench", "Deadlift", "UB Pull"}
DAYS = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
# conservative: bare "row"/"walk" are strength moves (Cable Row, Farmers Walk),
# so don't keyword them here — the dictionary decides those (Endurance group).
CARDIO_KW = re.compile(r"\b(run|jog|bike|cycl|swim|yoga|hike|ski|rowing|row erg|erg|elliptical|treadmill|stationary)\b", re.I)
NOTE_ONLY = re.compile(r"^\s*(off|rest|fasted|deload|travel|sick|skip|--|n/?a)\s*$", re.I)


def nums(text):
    if text is None:
        return []
    return [float(x) for x in re.findall(r"\d+\.?\d*", str(text).replace(",", " "))]


def epley(w, r):
    return round(w * (1 + r / 30.0), 1) if (w and r and r > 0) else None


def find_header_row(rows):
    for ri in range(min(6, len(rows))):
        cells = [str(c).strip().lower() if c else "" for c in rows[ri]]
        if any("monday" in c for c in cells) and any("sets" in c or "weight" in c for c in cells):
            return ri, cells
    return None, None


def day_columns(hdr_cells):
    out = {}
    for off, day in enumerate(DAYS):
        reps_c = weight_c = None
        for ci, h in enumerate(hdr_cells):
            if day in h:
                if "weight" in h:
                    weight_c = ci
                else:
                    reps_c = ci
        if reps_c is not None:
            out[off] = (reps_c, weight_c)
    return out


def parse_entry(reps_text, weight_text):
    """Return (exercise_name, list_of_set_dicts, confidence, note)."""
    s = str(reps_text).strip()
    if not s or NOTE_ONLY.match(s):
        return None, [], "skip", "note/off"
    name, _, spec = s.partition(":")
    name = name.strip()
    spec = spec.strip()
    resolved = DICT.resolve(name)
    is_cardio = bool(CARDIO_KW.search(name)) or (resolved and
                 DICT.by_id[resolved].goal_group == "Endurance")
    if is_cardio:
        note = f"{spec} | {weight_text}".strip(" |")
        return name, [{"sets": 1, "reps": None, "weight": None, "cardio": True}], "cardio", note

    wlist = nums(weight_text)
    m = re.search(r"(\d+)\s*[xX]\s*(\d+)", spec)   # NxM -> N sets of M reps
    if m:
        nsets, reps = int(m.group(1)), int(m.group(2))
        w = wlist[0] if wlist else None
        return name, [{"sets": nsets, "reps": reps, "weight": w}], "ok", ""
    rlist = [int(x) for x in re.findall(r"\d+", spec)]   # comma rep-list
    if rlist:
        sets = []
        for i, reps in enumerate(rlist):
            if len(wlist) == len(rlist):
                w = wlist[i]
            elif len(wlist) == 1:
                w = wlist[0]
            else:
                w = wlist[i] if i < len(wlist) else None
            sets.append({"sets": 1, "reps": reps, "weight": w})
        conf = "ok" if (wlist and len(wlist) in (1, len(rlist))) else "low"
        return name, sets, conf, ("" if conf == "ok" else "reps/weights length mismatch")
    return name, [], "unparsed", f"spec={spec!r} w={weight_text!r}"


def parse_workbook(path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows_out, unresolved, unparsed = [], Counter(), []
    stats = Counter()
    per_ex_index = Counter()
    sid = 0
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        hr, hdr = find_header_row(rows)
        if hr is None:
            continue
        daycols = day_columns(hdr)
        if not daycols:
            continue
        blocks = []
        for ri in range(hr + 1, len(rows)):
            a = rows[ri][0]
            if a and str(a).strip().lower().startswith("week"):
                blocks.append(ri)
        blocks.append(len(rows))
        tabname = ws.title
        for bi in range(len(blocks) - 1):
            start, end = blocks[bi], blocks[bi + 1]
            wk_date = None
            for ri in range(start, min(start + 3, end)):
                v = rows[ri][0]
                if isinstance(v, dt.datetime):
                    wk_date = v
                    break
            for off, (rc, wc) in daycols.items():
                day_date = (wk_date + dt.timedelta(days=off)).strftime("%Y-%m-%d") if wk_date else None
                sid += 1
                for ri in range(start, end):
                    reps_text = rows[ri][rc] if rc < len(rows[ri]) else None
                    weight_text = rows[ri][wc] if (wc is not None and wc < len(rows[ri])) else None
                    if reps_text in (None, ""):
                        continue
                    name, sets, conf, note = parse_entry(reps_text, weight_text)
                    stats[conf] += 1
                    if conf == "skip" or not name:
                        continue
                    ex_id = DICT.resolve(name)
                    if ex_id is None:
                        unresolved[name] += 1
                    group = DICT.by_id[ex_id].goal_group if ex_id else ""
                    if conf in ("unparsed", "low"):
                        unparsed.append((tabname, day_date, str(reps_text), str(weight_text), note))
                    ikey = (sid, ex_id or name)
                    for st in sets:
                        per_ex_index[ikey] += 1
                        reps = st.get("reps"); weight = st.get("weight"); nsets = st.get("sets", 1)
                        # DB convention: historical cells list per-dumbbell ("40s" = 40 each);
                        # the canonical store uses TOTAL weight, so double two-dumbbell lifts.
                        if weight and ex_id:
                            ex = DICT.by_id[ex_id]
                            if ex.attrs.get("bar") == "dumbbell" and ex.attrs.get("unilateral") != "yes":
                                weight *= 2
                        vol = round(nsets * reps * weight, 1) if (reps and weight) else None
                        est = epley(weight, reps) if (group in STRENGTH_GROUPS and weight and reps) else None
                        rows_out.append({
                            "set_id": len(rows_out) + 1, "session_id": sid, "date": day_date or "",
                            "exercise_id": ex_id or "", "raw_name": name, "goal_group": group,
                            "pri_acc": "", "set_index": per_ex_index[ikey], "sets": nsets,
                            "reps": reps if reps is not None else "",
                            "weight": weight if weight is not None else "",
                            "intensity": "", "rpe": "", "rest_min": "",
                            "volume": vol if vol is not None else "",
                            "unit": "min" if st.get("cardio") else "lb",
                            "est_1rm": est if est is not None else "",
                            "planned_reps": "", "planned_weight": "", "planned_intensity": "",
                            "is_planned_only": 0,
                            "notes": (f"[{tabname}] {note}").strip(),
                            "parse_confidence": conf,
                            "source": tabname,
                        })
    wb.close()
    return rows_out, unresolved, unparsed, stats


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    rows, unresolved, unparsed, stats = parse_workbook(args[0])
    dates = sorted(r["date"] for r in rows if r["date"])
    print(f"parsed set-rows : {len(rows)}")
    if dates:
        print(f"date range      : {dates[0]} .. {dates[-1]}")
    print("confidence      : " + ", ".join(f"{k}={v}" for k, v in stats.most_common()))
    resolved = sum(1 for r in rows if r["exercise_id"])
    print(f"resolved to dict: {resolved}/{len(rows)} ({100*resolved/max(1,len(rows)):.0f}%)")
    print(f"unresolved names: {len(unresolved)} distinct")
    for n, c in unresolved.most_common(25):
        print(f"    {c:3d}  {n}")
    print(f"\nunparsed/low-confidence entries: {len(unparsed)} (sample)")
    for t, d, rt, wt, note in unparsed[:15]:
        print(f"    [{t}] {rt!r} / {wt!r}  {note}")
    if out:
        cols = list(rows[0].keys()) if rows else []
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
        print(f"\nwrote {out}")
