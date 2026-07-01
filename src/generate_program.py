#!/usr/bin/env python3
"""
Generate a filled Program_Template.xlsx from a program spec.

  from generate_program import generate
  generate({"style":"531","weeks":3,"block_name":"July 5/3/1",
            "training_maxes":{"Squat":375,"Bench":315,"Deadlift":405,"OHP":170}},
           out="data/generated/July_531.xlsx")

The output uses the exact template layout, so parse_template.py round-trips it back
into canonical planned sets. Loads are written as the template's TM formula when a
method is TM-%-based (5/3/1), or as explicit Plan Load values otherwise (Madcow).

CLI:  TT_ROOT=<proj> python generate_program.py <spec.json> [--out path.xlsx]
"""
import os, sys, csv, json
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from programs import build_program, DEFAULT_TMS

FONT = "Arial"
COLS = ["Week","Date","Day","Exercise","TM Lift","Sets","Plan Int%","Plan Reps",
        "Plan Load","Act Reps","Act Load","RPE","Done","Notes"]
HROW = 9        # header at row 9 so the 4-row TM table (rows 4-7) never collides
TM_FIRST = 4


def _exercise_names():
    with open(os.path.join(ROOT, "data", "exercises.csv")) as f:
        return sorted({r["display_name"] for r in csv.DictReader(f)
                       if r["goal_group"] not in ("skip", "REVIEW", "")})


def generate(spec, out):
    tms = {**DEFAULT_TMS, **spec.get("training_maxes", {})}
    rows = build_program(spec)

    wb = Workbook()
    lists = wb.create_sheet("Lists"); lists.sheet_state = "hidden"
    names = _exercise_names(); lists["A1"] = "Exercise"
    for i, n in enumerate(names, start=2):
        lists.cell(i, 1, n)
    ex_range = f"Lists!$A$2:$A${len(names)+1}"

    ws = wb.create_sheet("Program", 0); ws.sheet_view.showGridLines = False
    HEAD = Font(name=FONT, bold=True, color="FFFFFF"); HFILL = PatternFill("solid", fgColor="2F5496")
    SUB = Font(name=FONT, bold=True, size=10)
    PLAN = PatternFill("solid", fgColor="FCE4D6"); ACT = PatternFill("solid", fgColor="E2EFDA")
    BLUE = Font(name=FONT, size=10, color="0000FF")
    thin = Side(style="thin", color="BFBFBF"); BORD = Border(left=thin, right=thin, top=thin, bottom=thin)
    C = Alignment(horizontal="center")

    ws["A1"] = spec.get("block_name", "PROGRAM"); ws["A1"].font = Font(name=FONT, bold=True, size=16, color="2F5496")
    ws["A2"] = "Block name:"; ws["A2"].font = SUB; ws["B2"] = spec.get("block_name", "")
    ws["A3"] = "Style / focus:"; ws["A3"].font = SUB
    ws["B3"] = f"{spec.get('style','')} — {spec.get('weeks','?')} weeks. {spec.get('_progression_note','')}"

    ws["D2"] = "TRAINING MAXES"; ws["D2"].font = SUB
    for j, h in enumerate(["Lift", "TM (lb)"]):
        c = ws.cell(3, 4 + j, h); c.font = HEAD; c.fill = HFILL; c.alignment = C; c.border = BORD
    for i, lift in enumerate(["Squat", "Bench", "Deadlift", "OHP"]):
        r = TM_FIRST + i
        ws.cell(r, 4, lift).border = BORD
        b = ws.cell(r, 5, tms.get(lift, "")); b.font = BLUE; b.border = BORD; b.alignment = C
    tm_range = f"$D${TM_FIRST}:$E${TM_FIRST+3}"

    for j, h in enumerate(COLS):
        c = ws.cell(HROW, 1 + j, h); c.font = HEAD; c.fill = HFILL; c.alignment = C; c.border = BORD
    for j, w in enumerate([6,11,18,26,10,6,9,9,10,9,9,6,6,30]):
        ws.column_dimensions[get_column_letter(1 + j)].width = w

    r = HROW + 1; first = r
    for row in rows:
        vals = [row["week"], "", row["day"], row["exercise"], row["tm_lift"], row["sets"],
                row["plan_int"], row["plan_reps"], None, "", "", "", "", row["notes"]]
        for j, v in enumerate(vals):
            c = ws.cell(r, 1 + j, v); c.font = Font(name=FONT, size=10); c.border = BORD
            if 1 + j in (7, 8, 9): c.fill = PLAN
            if 1 + j in (10, 11): c.fill = ACT
            if 1 + j in (1, 6, 7, 8, 12, 13): c.alignment = C
        pl = ws.cell(r, 9)
        if row.get("plan_load") is not None:
            pl.value = row["plan_load"]
        else:
            pl.value = (f'=IF(AND($E{r}<>"",$G{r}<>""),'
                        f'MROUND(VLOOKUP($E{r},{tm_range},2,FALSE)*$G{r},5),"")')
        pl.fill = PLAN; pl.border = BORD; pl.alignment = C
        if row["plan_int"] is not None:
            ws.cell(r, 7).number_format = "0%"
        r += 1
    last = r - 1

    dv = DataValidation(type="list", formula1=f"={ex_range}", allow_blank=True)
    ws.add_data_validation(dv); dv.add(f"D{first}:D{last}")
    dv2 = DataValidation(type="list", formula1='"Squat,Bench,Deadlift,OHP"', allow_blank=True)
    ws.add_data_validation(dv2); dv2.add(f"E{first}:E{last}")
    dv3 = DataValidation(type="list", formula1='"x"', allow_blank=True)
    ws.add_data_validation(dv3); dv3.add(f"M{first}:M{last}")
    ws.freeze_panes = f"A{HROW+1}"

    os.makedirs(os.path.dirname(out), exist_ok=True)
    wb.save(out)
    return out, len(rows)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    spec = json.load(open(args[0]))
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else \
        os.path.join(ROOT, "data", "generated", spec.get("block_name", "program").replace(" ", "_") + ".xlsx")
    path, n = generate(spec, out)
    print(f"wrote {path} ({n} planned rows)")
