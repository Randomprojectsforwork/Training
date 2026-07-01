#!/usr/bin/env python3
"""
Second-pass auto-classification of the dictionary, using an expanded rule set to
catch common misses (OH Press, crunches, leg press, pushdowns, cleans, ...) and
to DROP non-exercise notes ("Off", "Rest", "Fasting") that leaked in from the
historical free-text cells.

Only touches rows with status in {review, auto, auto-historical}; never changes a
row you've marked 'curated'. Run after extend_dictionary.py, before generating the
review workbook, so the human review list is as short as possible.
"""
import csv, os, re

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "data", "exercises.csv")

NON_EXERCISE = re.compile(r"^(off|rest|rest \d+ ?min|\d+ ?min rest|fasting|fasted|deload|"
                          r"travel|sick|nap|sleep|stretch|mobility|warm ?up|cool ?down|"
                          r"coc|prp|prp recovery|amrap|for time|for reps|wod|circuit)\b", re.I)

# extra rules layered on top of the bootstrap classifier's misses. first hit wins.
EXTRA_RULES = [
    (r"oh press|overhead press|military press|shoulder press|ohp|push press|z press", "Bench", "Overhead Press"),
    (r"reverse crunch|crunch|sit ?up|v ?up|toes to bar|t2b", "Core", "Anti-Extension"),
    (r"\bpike\b|hanging pike|hang pike|sb pike|swiss ball pike", "Core", "Anti-Extension"),
    (r"leg press", "Squat", "Leg Press"),
    (r"leg extension", "Squat", "Leg Extension"),
    (r"tri pushdown|pushdown|tricep|tri ext|skull|elbows out tri", "Bench", "Tricep Extension"),
    (r"\bfly\b|pec ?dec|chest fly", "Bench", "Chest Fly"),
    (r"lat raise|lateral raise|side raise", "Bench", "Shoulder Raise"),
    (r"front raise|plate raise|scap raise", "Bench", "Shoulder Raise"),
    (r"shoulder complex|shoulder press complex|cuban", "Rehab", "Shoulder Rehab"),
    (r"\bclean\b|power clean|hang clean|clean and|snatch", "Deadlift", "Olympic Lift"),
    (r"kb swing|kettlebell swing|swing", "Deadlift", "Kettlebell Swing"),
    (r"box jump|\bbj\b|sl bj|broad jump|depth jump", "Squat", "Plyometric"),
    (r"good ?morning", "Deadlift", "Good Morning"),
    (r"calf", "Rehab", "Calf Raise"),
    (r"biceps? curl|db curl|bb curl|hammer curl|reverse curl|wrist curl|preacher", "UB Pull", "Biceps Curl"),
    (r"lat pulldown|pulldown|lat pull", "UB Pull", "Lat Pulldown"),
    (r"\brow\b|pendlay|meadows|t-?bar|bor\b", "UB Pull", "Row"),
    (r"pull ?up|chin ?up|chins|pullup", "UB Pull", "Vertical Pull"),
    (r"dip", "Bench", "Dip"),
    (r"pushup|push-?up", "Bench", "Pushup"),
    (r"air squat|goblet squat", "Squat", "Squat (bodyweight/light)"),
    (r"lunge", "Squat", "Lunge"),
    (r"rdl|romanian", "Deadlift", "RDL"),
    (r"palloff|pallof", "Core", "Anti-Rotation"),
    (r"plank|dead bug|bird dog|ab roll|stir the pot|candlestick|hollow", "Core", "Anti-Extension"),
    (r"carry|farmer|suitcase|sack|yoke", "Core", "Loaded Carry"),
]

def norm(s):
    s = s.lower().strip()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()

def reclassify(name):
    n = norm(name)
    for pat, g, m in EXTRA_RULES:
        if re.search(pat, n):
            return g, m
    return None

if __name__ == "__main__":
    rows = list(csv.DictReader(open(CSV)))
    cols = list(rows[0].keys())
    kept, dropped, fixed = [], 0, 0
    for r in rows:
        if r["status"] == "curated":
            kept.append(r); continue
        if NON_EXERCISE.match(r["display_name"].strip()):
            dropped += 1; continue
        if r["goal_group"] in ("REVIEW", "") or r["status"] == "auto-historical":
            res = reclassify(r["display_name"])
            if res:
                r["goal_group"], r["movement"] = res
                if r["status"] == "review":
                    r["status"] = "auto-historical"
                fixed += 1
        kept.append(r)

    with open(CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(kept)

    still_review = sum(1 for r in kept if r["goal_group"] == "REVIEW")
    print(f"dropped non-exercise notes : {dropped}")
    print(f"reclassified by extra rules : {fixed}")
    print(f"remaining REVIEW (unknown)  : {still_review}")
    print(f"dictionary now              : {len(kept)} variants")
