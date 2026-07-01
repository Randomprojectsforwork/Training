#!/usr/bin/env python3
"""
Program methodology engine.

Each methodology turns a `spec` dict into a list of planned rows in the canonical
template shape. A row is:
    {week, day, exercise, tm_lift, sets, plan_int, plan_reps, plan_load, notes}
- plan_int is a fraction of the training max (the template computes load), OR
- plan_load is an explicit weight (used when a method isn't TM-%-based, e.g. Madcow).

Two ways to choose exercises:
  * spec["days"] lists exact exercises  -> "I pick the lifts, you fill the numbers"
  * spec omits them                     -> auto-select from the taxonomy by usage
                                           (handles "a Madcow-style program" asks)

Spec fields (all optional unless noted):
  style            : "531" | "madcow" | "hypertrophy"   (required)
  weeks            : int
  training_maxes   : {"Squat":375,"Bench":315,"Deadlift":405,"OHP":170}
  days             : [ {"label","main":["Squat",...],"accessories":[...]} ]
  accessories_per_day : int (auto mode, default 3)
  muscle_groups    : [ {"group","exercises","min_sets","peak_sets","n_exercises"} ] (hypertrophy)
  block_name       : str
"""
import os, csv

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LIFT_GROUP = {"Squat": "Squat", "Bench": "Bench", "Deadlift": "Deadlift", "OHP": "Bench"}
# preferred movement so OHP picks an overhead press (not a bench), etc.
LIFT_MOVEMENT = {"Squat": "Competition Squat", "Bench": "Bench Press",
                 "Deadlift": "Conventional Deadlift", "OHP": "Overhead Press"}
DEFAULT_TMS = {"Squat": 375, "Bench": 315, "Deadlift": 405, "OHP": 170}


def _load_usage():
    """display_name -> (goal_group, movement, log_count, is_competition)."""
    rows = {}
    with open(os.path.join(ROOT, "data", "exercises.csv")) as f:
        for r in csv.DictReader(f):
            if r["goal_group"] in ("skip", "Activity", "REVIEW", ""):
                continue
            rows[r["display_name"]] = (r["goal_group"], r["movement"],
                                       int(r.get("log_count") or 0), r.get("is_competition"))
    return rows


def _main_exercise_for(lift, usage):
    """Most-used variant for a TM lift, preferring its canonical movement."""
    group = LIFT_GROUP.get(lift, lift)
    want_move = LIFT_MOVEMENT.get(lift)
    cands = [(n, u[2]) for n, u in usage.items() if u[0] == group]
    if not cands:
        return lift
    move = [(n, c) for n, c in cands if want_move and usage[n][1] == want_move]
    if move:
        return max(move, key=lambda x: x[1])[0]
    comp = [(n, c) for n, c in cands if usage[n][3] == "yes"]
    return max(comp or cands, key=lambda x: x[1])[0]


def _auto_accessories(group, n, usage, exclude):
    cands = [(name, u[2]) for name, u in usage.items() if u[0] == group and name not in exclude]
    cands.sort(key=lambda x: -x[1])
    return [name for name, _ in cands[:n]]


# --------------------------------------------------------------------- 5/3/1
_531_WAVE = {
    1: [(0.65, "5"), (0.75, "5"), (0.85, "5+")],
    2: [(0.70, "3"), (0.80, "3"), (0.90, "3+")],
    3: [(0.75, "5"), (0.85, "3"), (0.95, "1+")],
}
_531_BUMP = {"OHP": 5, "Bench": 10, "Squat": 15, "Deadlift": 15}


def build_531(spec):
    usage = _load_usage()
    weeks = spec.get("weeks", 3)
    days = spec.get("days") or _default_days(spec)
    acc_n = spec.get("accessories_per_day", 3)
    rows = []
    for wk in range(1, weeks + 1):
        cw = ((wk - 1) % 3) + 1
        for day in days:
            label = day["label"]
            for lift in day.get("main", []):
                ex = _main_exercise_for(lift, usage)
                for inten, reps in _531_WAVE[cw]:
                    rows.append(dict(week=wk, day=label, exercise=ex, tm_lift=lift, sets=1,
                                     plan_int=inten, plan_reps=reps, plan_load=None,
                                     notes="5/3/1" + (" (AMRAP)" if "+" in reps else "")))
                accs = day.get("accessories") or _auto_accessories(LIFT_GROUP.get(lift, lift), acc_n, usage, {ex})
                for a in accs:
                    rows.append(dict(week=wk, day=label, exercise=a, tm_lift="", sets=3,
                                     plan_int=None, plan_reps="8-12", plan_load=None,
                                     notes="accessory (RPE 7-9)"))
    spec.setdefault("_progression_note", "Next cycle: TM +" + ", ".join(f"{k} {v}" for k, v in _531_BUMP.items()))
    return rows


# --------------------------------------------------------------------- Madcow 5x5
_MADCOW_RAMP = [0.50, 0.625, 0.75, 0.875, 1.00]
_MADCOW_INCR = {"Squat": 10, "Deadlift": 10, "Bench": 5, "OHP": 5}


def build_madcow(spec):
    usage = _load_usage()
    weeks = spec.get("weeks", 5)
    tms = {**DEFAULT_TMS, **spec.get("training_maxes", {})}
    top1 = spec.get("top_sets") or {k: round(v * 0.80 / 5) * 5 for k, v in tms.items()}
    days = spec.get("days") or [
        {"label": "Heavy (Mon)", "main": ["Squat", "Bench", "Deadlift"], "scheme": "ramp5"},
        {"label": "Light (Wed)", "main": ["Squat", "OHP"], "scheme": "light"},
        {"label": "PR (Fri)", "main": ["Squat", "Bench"], "scheme": "pr"},
    ]
    rows = []
    for wk in range(1, weeks + 1):
        for day in days:
            for lift in day.get("main", []):
                topw = top1.get(lift, 0) + _MADCOW_INCR.get(lift, 5) * (wk - 1)
                ex = _main_exercise_for(lift, usage)
                sch = day.get("scheme", "ramp5")
                if sch == "ramp5":
                    for pct in _MADCOW_RAMP:
                        rows.append(_mc(wk, day["label"], ex, 1, "5", round(topw * pct / 5) * 5, "ramp to top 5x5"))
                elif sch == "light":
                    rows.append(_mc(wk, day["label"], ex, 4, "5", round(topw * 0.75 / 5) * 5, "light day"))
                elif sch == "pr":
                    for pct in _MADCOW_RAMP[:4]:
                        rows.append(_mc(wk, day["label"], ex, 1, "5", round(topw * pct / 5) * 5, "ramp"))
                    rows.append(_mc(wk, day["label"], ex, 1, "3", round((topw + _MADCOW_INCR.get(lift, 5)) / 5) * 5, "PR top triple"))
    return rows


def _mc(wk, day, ex, sets, reps, load, note):
    return dict(week=wk, day=day, exercise=ex, tm_lift="", sets=sets,
                plan_int=None, plan_reps=reps, plan_load=load, notes=note)


# ------------------------------------------------------- Hypertrophy (volume landmarks)
def build_hypertrophy(spec):
    usage = _load_usage()
    weeks = spec.get("weeks", 4)
    days = spec.get("days") or _default_days(spec)
    groups = spec.get("muscle_groups", [])
    rows = []
    for wk in range(1, weeks + 1):
        deload = (wk == weeks and weeks >= 4)
        for grp in groups:
            g = grp["group"]; mn, pk = grp.get("min_sets", 9), grp.get("peak_sets", 15)
            frac = 0 if weeks == 1 else (wk - 1) / (weeks - 1)
            wk_sets = mn if deload else round(mn + (pk - mn) * frac)
            exs = grp.get("exercises") or _auto_accessories(g, grp.get("n_exercises", 3), usage, set())
            per = max(1, round(wk_sets / max(1, len(exs))))
            day = days[(abs(hash(g)) % len(days))]["label"] if days else "Day 1"
            for ex in exs:
                rows.append(dict(week=wk, day=day, exercise=ex, tm_lift="", sets=per,
                                 plan_int=None, plan_reps="8-12", plan_load=None,
                                 notes=f"{g} volume ({'deload' if deload else str(wk_sets)+' sets/wk'}), RPE 7-9"))
    return rows


def _default_days(spec):
    n = spec.get("days_per_week", 4)
    layouts = {
        3: [{"label": "Full A", "main": ["Squat", "Bench"]},
            {"label": "Full B", "main": ["Deadlift", "OHP"]},
            {"label": "Full C", "main": ["Squat", "Bench"]}],
        4: [{"label": "Squat + Bench", "main": ["Squat", "Bench"]},
            {"label": "OHP day", "main": ["OHP"]},
            {"label": "Deadlift day", "main": ["Deadlift"]},
            {"label": "Bench + Squat", "main": ["Bench", "Squat"]}],
    }
    return layouts.get(n, layouts[4])


def build_program(spec):
    style = spec["style"]
    if style == "531":
        return build_531(spec)
    if style == "madcow":
        return build_madcow(spec)
    if style == "hypertrophy":
        return build_hypertrophy(spec)
    raise ValueError(f"unknown style {style!r}")
