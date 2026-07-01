#!/usr/bin/env python3
"""
Analytics over the canonical training data.

Reusable functions (import these to explore interactively with Claude) plus a CLI
that writes a Training_Analytics.xlsx summary:

    monthly / weekly training volume by goal group
    estimated-1RM trend (best per month) for the main lifts
    goal progress vs the Standards-tab targets (data/goals.csv)
    same-lift comparison using the taxonomy similarity engine

By default it reads data/sets.csv (the clean 2024-25 tidy log). Pass
--include-historical to also pull data/sets_historical.csv (tagged, lower
confidence) for deeper year-over-year once you've curated it.
"""
import os, sys, argparse
import pandas as pd

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from trainlog.dictionary import Dictionary

DICT = Dictionary.load(os.path.join(ROOT, "data", "exercises.csv"))


def load(include_historical=False, min_confidence=("ok",)):
    frames = []
    main = pd.read_csv(os.path.join(ROOT, "data", "sets.csv"))
    main["src_tier"] = "log"
    frames.append(main)
    if include_historical:
        hp = os.path.join(ROOT, "data", "sets_historical.csv")
        if os.path.exists(hp):
            h = pd.read_csv(hp)
            if "parse_confidence" in h.columns:
                h = h[h["parse_confidence"].isin(min_confidence)]
            h["src_tier"] = "historical"
            frames.append(h)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for c in ("reps", "weight", "sets", "volume", "est_1rm"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    # attach movement from the dictionary
    df["movement"] = df["exercise_id"].map(lambda x: DICT.by_id[x].movement if x in DICT.by_id else "")
    # Activity = tracked but excluded from analytics (backpacking, hunting, etc.)
    df = df[df["goal_group"].notna() & ~df["goal_group"].isin(["skip", "REVIEW", "Activity", ""])]
    return df


def monthly_volume(df, groups=("Squat", "Bench", "Deadlift", "UB Pull", "Core")):
    d = df[df["goal_group"].isin(groups) & df["volume"].notna()].copy()
    d["month"] = d["date"].dt.to_period("M").astype(str)
    piv = d.pivot_table(index="month", columns="goal_group", values="volume",
                        aggfunc="sum").round(0)
    return piv.reindex(columns=[g for g in groups if g in piv.columns])


def weekly_volume(df, groups=("Squat", "Bench", "Deadlift")):
    d = df[df["goal_group"].isin(groups) & df["volume"].notna()].copy()
    d["week"] = d["date"].dt.to_period("W").astype(str)
    return d.pivot_table(index="week", columns="goal_group", values="volume", aggfunc="sum").round(0)


def e1rm_by_month(df, movement):
    d = df[(df["movement"] == movement) & df["est_1rm"].notna()].copy()
    d["month"] = d["date"].dt.to_period("M").astype(str)
    return d.groupby("month")["est_1rm"].max().round(1)


def goal_progress(df):
    goals = pd.read_csv(os.path.join(ROOT, "data", "goals.csv"))
    out = []
    for _, g in goals.iterrows():
        current = None
        if g["metric"] == "est_1rm":
            sub = df.copy()
            if pd.notna(g.get("movement")) and g["movement"]:
                sub = sub[sub["movement"] == g["movement"]]
            elif pd.notna(g.get("goal_group")) and g["goal_group"]:
                sub = sub[sub["goal_group"] == g["goal_group"]]
            if not sub["est_1rm"].dropna().empty:
                current = round(sub["est_1rm"].max(), 1)
        pct = round(100 * current / g["target_value"], 0) if current else None
        out.append({"goal": g["title"], "metric": g["metric"], "target": g["target_value"],
                    "current_best": current, "pct_of_target": pct})
    return pd.DataFrame(out)


def compare_similar(df, exercise_id, top=6):
    """Most recent set of exercise_id vs best historical set of similar lifts."""
    cands = [c for c, _ in DICT.most_similar(exercise_id, top=20)] + [exercise_id]
    d = df[df["exercise_id"].isin(cands) & df["est_1rm"].notna()].copy()
    rows = []
    for exid in cands:
        s = d[d["exercise_id"] == exid]
        if s.empty:
            continue
        best = s.loc[s["est_1rm"].idxmax()]
        rows.append({"exercise": DICT.by_id[exid].display_name,
                     "similarity": DICT.similarity(exercise_id, exid),
                     "best_e1rm": round(best["est_1rm"], 1),
                     "on": best["date"].date() if pd.notna(best["date"]) else None})
    return pd.DataFrame(rows).sort_values(["similarity", "best_e1rm"], ascending=False)


def build_report(include_historical=False):
    df = load(include_historical=include_historical)
    out = os.path.join(ROOT, "data", "Training_Analytics.xlsx")
    with pd.ExcelWriter(out, engine="openpyxl") as xl:
        monthly_volume(df).to_excel(xl, sheet_name="Monthly Volume")
        # e1RM trend table across main lifts
        lifts = {"Competition Squat": "Squat (comp)", "Bench Press": "Bench",
                 "Conventional Deadlift": "Conv DL", "Sumo Deadlift": "Sumo DL",
                 "Overhead Press": "OHP"}
        e = pd.DataFrame({label: e1rm_by_month(df, mv) for mv, label in lifts.items()})
        e.to_excel(xl, sheet_name="e1RM by Month")
        goal_progress(df).to_excel(xl, sheet_name="Goal Progress", index=False)
    return out, df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-historical", action="store_true")
    a = ap.parse_args()
    out, df = build_report(a.include_historical)
    print(f"rows analyzed: {len(df)}  ({df['date'].min().date()} .. {df['date'].max().date()})")
    print(f"\nMonthly volume by group:\n{monthly_volume(df)}")
    print(f"\nGoal progress:\n{goal_progress(df).to_string(index=False)}")
    print(f"\nwrote {out}")
