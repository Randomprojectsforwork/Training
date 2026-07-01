#!/usr/bin/env python3
"""
Merge edits from data/Curate_Exercises.xlsx back into data/exercises.csv.

For each row you touched (goal_group or movement changed, or Reviewed?='x'):
  - update goal_group / movement / notes
  - set status='curated' so future rebuilds never re-touch it
Merge-safe: rows you didn't touch are left untouched.
"""
import csv, os
import openpyxl

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "data", "exercises.csv")
XLSX = os.path.join(ROOT, "data", "Curate_Exercises.xlsx")

wb = openpyxl.load_workbook(XLSX, data_only=True)
ws = wb["Curate"]
hdr = None
for ri in range(1, 8):
    vals = [str(ws.cell(ri, c).value).strip().lower() if ws.cell(ri, c).value else "" for c in range(1, 12)]
    if "exercise_id" in vals:
        hdr = ri; cmap = {v: i + 1 for i, v in enumerate(vals) if v}; break
assert hdr, "header not found"

edits = {}
for ri in range(hdr + 1, ws.max_row + 1):
    exid = ws.cell(ri, cmap["exercise_id"]).value
    if not exid:
        continue
    g = ws.cell(ri, cmap["goal_group"]).value
    m = ws.cell(ri, cmap["movement"]).value
    reviewed = str(ws.cell(ri, cmap["reviewed?"]).value or "").strip().lower() == "x"
    note = ws.cell(ri, cmap["your notes"]).value if "your notes" in cmap else None
    if g or m or reviewed:
        edits[str(exid)] = {"goal_group": g, "movement": m, "reviewed": reviewed, "notes": note}

rows = list(csv.DictReader(open(CSV)))
cols = list(rows[0].keys())
n = 0
for row in rows:
    e = edits.get(row["exercise_id"])
    if not e:
        continue
    if e["goal_group"]:
        row["goal_group"] = e["goal_group"]
    if e["movement"]:
        row["movement"] = e["movement"]
    if e["notes"]:
        row["notes"] = e["notes"]
    row["status"] = "curated"
    n += 1
with open(CSV, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
print(f"applied {n} curated rows to {CSV}")
