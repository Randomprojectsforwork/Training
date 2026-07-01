#!/usr/bin/env python3
"""
Generate data/Curate_Exercises.xlsx — a focused review surface for the dictionary.

Shows the rows that most benefit from a human pass (status = review or
auto-historical), highest-usage first, with a dropdown for goal_group so
categories stay valid. You edit in Excel; then apply_curation.py merges your
edits back into data/exercises.csv (merge-safe).
"""
import csv, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data", "exercises.csv")
OUT = os.path.join(ROOT, "data", "Curate_Exercises.xlsx")

GROUPS = ["Squat","Bench","Deadlift","UB Pull","Core","Rehab","Endurance",
          "Conditioning","Metcon component","Not an exercise / skip"]

rows = list(csv.DictReader(open(SRC)))
def rank(r):
    order = {"review": 0, "auto-historical": 1, "auto": 2}.get(r["status"], 3)
    return (order, -int(r.get("log_count") or 0))
need = [r for r in rows if r["status"] in ("review", "auto-historical")]
need.sort(key=rank)

FONT = "Arial"
wb = Workbook()

lst = wb.create_sheet("Movements (reference)")
lst["A1"] = "Existing movements (reuse these names where possible)"; lst["A1"].font = Font(name=FONT, bold=True)
movements = sorted(set(r["movement"] for r in rows if r["movement"] and r["goal_group"] != "REVIEW"))
for i, m in enumerate(movements, start=2):
    lst.cell(i, 1, m)

ws = wb.create_sheet("Curate", 0)
ws.sheet_view.showGridLines = False
HEAD = Font(name=FONT, bold=True, color="FFFFFF"); HFILL = PatternFill("solid", fgColor="2F5496")
EDIT = PatternFill("solid", fgColor="FFF2CC")
thin = Side(style="thin", color="D9D9D9"); BORD = Border(left=thin,right=thin,top=thin,bottom=thin)

ws.cell(1, 1, "Curate exercises — fix goal_group / movement, then mark Reviewed = x").font = \
    Font(name=FONT, bold=True, size=13, color="2F5496")
ws.cell(2, 1, "Yellow columns are the ones to edit. Leave a row blank to keep the current guess. "
              "Set 'Not an exercise / skip' or 'Metcon component' in goal_group to keep them out of "
              "strength analysis. You only need the orange (REVIEW) + high-usage rows.").font = \
    Font(name=FONT, size=9, italic=True)

COLS = ["exercise_id","display_name","log_count","aliases",
        "goal_group","movement","status","Reviewed?","your notes"]
HR = 4
for j, h in enumerate(COLS):
    c = ws.cell(HR, 1 + j, h); c.font = HEAD; c.fill = HFILL; c.alignment = Alignment(horizontal="center"); c.border = BORD
for j, w in enumerate([26,28,8,34,20,22,15,10,26]):
    ws.column_dimensions[get_column_letter(1 + j)].width = w

r = HR + 1
for row in need:
    vals = [row["exercise_id"], row["display_name"], int(row.get("log_count") or 0),
            row["aliases"], row["goal_group"], row["movement"], row["status"], "", ""]
    for j, v in enumerate(vals):
        c = ws.cell(r, 1 + j, v); c.font = Font(name=FONT, size=10); c.border = BORD
        if 1 + j in (5, 6, 8, 9):
            c.fill = EDIT
        if row["goal_group"] == "REVIEW" and 1 + j == 5:
            c.fill = PatternFill("solid", fgColor="F8CBAD")
    r += 1
last = r - 1

dv = DataValidation(type="list", formula1='"%s"' % ",".join(GROUPS), allow_blank=True)
ws.add_data_validation(dv); dv.add(f"E{HR+1}:E{last}")
dv2 = DataValidation(type="list", formula1='"x"', allow_blank=True)
ws.add_data_validation(dv2); dv2.add(f"H{HR+1}:H{last}")
ws.freeze_panes = f"A{HR+1}"

wb.save(OUT)
print(f"wrote {OUT}")
print(f"rows to review: {len(need)} (of {len(rows)} total; "
      f"{sum(1 for r in rows if r['status']=='review')} unclassified REVIEW)")
