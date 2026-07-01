#!/usr/bin/env python3
"""
Build a first-pass canonical exercise dictionary from historical logs.

The dictionary is the editable source of truth that maps every raw exercise
name Evan has ever typed to a canonical variant, and organizes variants into a
three-level hierarchy so that distinct lifts stay distinct for like-for-like
comparison but still roll up to a shared training goal:

    goal_group   e.g. "Squat"          -> what goal it advances (rolls up)
      movement   e.g. "Box Squat"      -> the base lift (near-identical variants share this)
        variant  e.g. "14in PL Box Squat, oly shoes" -> the specific lift you actually did

Everything below `movement` is captured as attribute columns (box_height_in,
bar, footwear, grip, pause, deficit_in, unilateral, ...), so:
  - a 16in and a 14in box squat share movement="Box Squat" and differ only in
    box_height_in  -> flagged "very similar" by the analytics layer
  - a PL Squat in oly shoes shares goal_group="Squat" but has a different
    movement -> "same goal, different lift"

This script writes data/exercises.csv. It is meant to be run once to bootstrap,
after which the CSV is hand-edited. Re-running merges new raw names without
clobbering human edits (see merge logic at the bottom).
"""
import csv, os, re
from collections import Counter, defaultdict
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRAINING_DIR = os.path.dirname(ROOT)  # the "Training" folder
OUT = os.path.join(ROOT, "data", "exercises.csv")

LOG_FILES = [
    "2026 Training Plan.xlsx",
    "Previous Training Logs/2023 Training Plan.xlsx",
    "Previous Training Logs/2021 to 2022 Training Plan.xlsx",
]

# ---------------------------------------------------------------- extraction
def extract_raw_names():
    counts = Counter()
    cat_of = {}
    for f in LOG_FILES:
        path = os.path.join(TRAINING_DIR, f)
        if not os.path.exists(path):
            continue
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            for hi, row in enumerate(rows):
                cells = [str(c).strip().lower() if c is not None else "" for c in row]
                if "exercise" in cells and ("category" in cells or "pri/acc" in cells):
                    ex_col = cells.index("exercise")
                    cat_col = cells.index("category") if "category" in cells else None
                    for r2 in rows[hi + 1:]:
                        ex = r2[ex_col] if ex_col < len(r2) else None
                        if ex and isinstance(ex, str) and ex.strip():
                            name = ex.strip()
                            counts[name] += 1
                            if cat_col is not None and cat_col < len(r2) and r2[cat_col]:
                                cat_of.setdefault(name, str(r2[cat_col]).strip())
                    break
        wb.close()
    return counts, cat_of

# ---------------------------------------------------------------- normalization
def norm_key(s):
    """Whitespace/case/punct-insensitive key for alias de-duplication."""
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # common typo repairs
    s = s.replace("wak", "walk").replace("staionary", "stationary")
    return s

# ---------------------------------------------------------------- attribute parsing
def parse_attributes(name):
    n = name.lower()
    a = {}
    m = re.search(r"(\d+)\s*in", n)
    if m and ("box" in n or "deficit" in n or "step" in n):
        if "deficit" in n:
            a["deficit_in"] = int(m.group(1))
        else:
            a["box_height_in"] = int(m.group(1))
    # bar / equipment
    if "ssb" in n: a["bar"] = "SSB"
    elif "trap bar" in n or "trap-bar" in n: a["bar"] = "trap"
    elif re.search(r"\bdb\b", n): a["bar"] = "dumbbell"
    elif re.search(r"\bkb\b", n): a["bar"] = "kettlebell"
    elif "belt squat" in n: a["bar"] = "belt-machine"
    elif "hack squat" in n: a["bar"] = "hack-machine"
    elif "cable" in n: a["bar"] = "cable"
    elif "band" in n: a["bar"] = "band"
    else: a["bar"] = "barbell"
    # footwear
    if "oly" in n: a["footwear"] = "oly-shoes"
    elif "flat shoe" in n or "flat-shoe" in n: a["footwear"] = "flat"
    # grip
    if re.search(r"\bwg\b", n) or "wide grip" in n: a["grip"] = "wide"
    elif re.search(r"\bng\b", n) or "narrow" in n: a["grip"] = "narrow"
    elif re.search(r"\bmg\b", n) or "medium grip" in n: a["grip"] = "medium"
    elif re.search(r"\bfg\b", n): a["grip"] = "false"
    # execution modifiers
    if "pause" in n or "spoto" in n: a["pause"] = "yes"
    if "tempo" in n: a["tempo"] = "yes"
    if "feet up" in n or re.search(r"\bfu\b", n) or "feet-up" in n: a["feet_up"] = "yes"
    if re.search(r"\bb-?stance\b", n) or "single leg" in n or re.search(r"\bsl\b", n) \
       or re.search(r"\bsa\b", n) or "single arm" in n or "b-stance" in n:
        a["unilateral"] = "yes"
    if "pin" in n or "from pins" in n: a["from_pins"] = "yes"
    return a

# ---------------------------------------------------------------- movement mapping
# Ordered keyword rules: first hit wins. (pattern, goal_group, movement)
MOVEMENT_RULES = [
    # ---- Squat
    (r"box squat|box jump", "Squat", "Box Squat"),
    (r"belt squat", "Squat", "Belt Squat"),
    (r"hack squat", "Squat", "Hack Squat"),
    (r"front squat", "Squat", "Front Squat"),
    (r"ssb squat", "Squat", "SSB Squat"),
    (r"hi ?bar|high bar", "Squat", "High Bar Squat"),
    (r"oly squat|oly pause squat", "Squat", "Competition Squat"),
    (r"pl squat|comp.*squat", "Squat", "Competition Squat"),
    (r"single leg squat", "Squat", "Single Leg Squat"),
    (r"lunge", "Squat", "Lunge"),
    (r"step up", "Squat", "Step Up"),
    (r"\bsquat\b", "Squat", "Squat (generic)"),
    # ---- Deadlift / posterior
    (r"sumo", "Deadlift", "Sumo Deadlift"),
    (r"mixed deadlift", "Deadlift", "Mixed Deadlift"),
    (r"conv.*dead|conventional dead", "Deadlift", "Conventional Deadlift"),
    (r"\brdl\b", "Deadlift", "RDL"),
    (r"sldl", "Deadlift", "Stiff Leg Deadlift"),
    (r"good morning", "Deadlift", "Good Morning"),
    (r"ham ?curl|hamstinger|natural ham", "Deadlift", "Hamstring Curl"),
    (r"suitcase dl|single leg db dl", "Deadlift", "Unilateral Deadlift"),
    (r"\bdeadlift\b|\bdl\b", "Deadlift", "Deadlift (generic)"),
    # ---- Bench / press
    (r"incline", "Bench", "Incline Press"),
    (r"spoto|pin bench", "Bench", "Bench Press"),
    (r"ohp|overhead|schwarzenegger press|push press", "Bench", "Overhead Press"),
    (r"dip", "Bench", "Dip"),
    (r"skull|tricep|tri ext|elbows out tri", "Bench", "Tricep Extension"),
    (r"lateral raise|scap raise|front raise|front plate|plate raise", "Bench", "Shoulder Raise"),
    (r"pushup|push-up", "Bench", "Pushup"),
    (r"bench", "Bench", "Bench Press"),
    # ---- UB Pull
    (r"pendlay|meadows|bor\b|\brow\b|t-bar", "UB Pull", "Row"),
    (r"pull ?up|pullup|chin", "UB Pull", "Vertical Pull"),
    (r"lat pull|pulldown", "UB Pull", "Lat Pulldown"),
    (r"shrug", "UB Pull", "Shrug"),
    (r"curl", "UB Pull", "Biceps Curl"),
    (r"upright row", "UB Pull", "Upright Row"),
    (r"rear delt|face pull|pullapart|defranco", "UB Pull", "Rear Delt"),
    # ---- Core
    (r"palloff|pallof", "Core", "Anti-Rotation"),
    (r"ab ?roll|stir the pot|candlestick|hang pike|hang.*leg raise|leg raise|dead bug", "Core", "Anti-Extension"),
    (r"suitcase|farmer|sack walk|oh db walk|carry", "Core", "Loaded Carry"),
    (r"side plank|copenhagen|bird dog|hip abduction|glute bridge|glute med", "Core", "Stability"),
    (r"landmine|twist|chop|rotation", "Core", "Rotation"),
    # ---- Rehab
    (r"pogo", "Rehab", "Plyometric Rehab"),
    (r"calf raise", "Rehab", "Calf Raise"),
    (r"cuban|ext.*rot|shld rot|shoulder rot|face pull", "Rehab", "Shoulder Rehab"),
    (r"cr\b|counter.?rot", "Rehab", "Counter-Rotation"),
    # ---- Conditioning / endurance
    (r"treadmill run|^run$|run/walk|hike", "Endurance", "Run"),
    (r"treadmill walk|^walk$|incline treadmill", "Endurance", "Walk"),
    (r"bike|mtb|mountain bike", "Endurance", "Bike"),
    (r"ski|row erg|erg", "Endurance", "Other Cardio"),
]

def classify(name, category_hint):
    n = norm_key(name)
    for pat, group, movement in MOVEMENT_RULES:
        if re.search(pat, n):
            return group, movement
    # fall back to logged category
    if category_hint:
        return category_hint, category_hint + " (unclassified)"
    return "REVIEW", "REVIEW"

# ---------------------------------------------------------------- build
def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

CURATED_FIELDS = ["goal_group","movement","bar","footwear","grip","box_height_in",
                  "deficit_in","pause","tempo","feet_up","unilateral","from_pins",
                  "is_competition","status","notes"]

def load_existing():
    """Return {norm_key_of_any_alias_or_id: existing_row} for merge-safe rebuild."""
    if not os.path.exists(OUT):
        return {}, {}
    by_key, by_id = {}, {}
    with open(OUT, newline="") as f:
        for r in csv.DictReader(f):
            by_id[r["exercise_id"]] = r
            keys = [r["exercise_id"], r["display_name"]] + \
                   [a.strip() for a in (r.get("aliases") or "").split("|") if a.strip()]
            for k in keys:
                by_key[norm_key(k)] = r
    return by_key, by_id

def build():
    counts, cat_of = extract_raw_names()
    existing_by_key, _ = load_existing()   # preserve human edits
    # group raw names by (canonical normalized variant). We treat each distinct
    # norm_key as its own variant, then attach the most common raw spelling as
    # the display name and the rest as aliases.
    variants = defaultdict(lambda: {"raw": Counter()})
    for name, c in counts.items():
        variants[norm_key(name)]["raw"][name] += c

    rows = []
    for key, d in variants.items():
        display = d["raw"].most_common(1)[0][0]
        aliases = [r for r, _ in d["raw"].most_common() if r != display]
        total = sum(d["raw"].values())
        group, movement = classify(display, cat_of.get(display))
        attrs = parse_attributes(display)
        row = {
            "exercise_id": slug(display),
            "display_name": display,
            "goal_group": group,
            "movement": movement,
            "bar": attrs.get("bar", ""),
            "footwear": attrs.get("footwear", ""),
            "grip": attrs.get("grip", ""),
            "box_height_in": attrs.get("box_height_in", ""),
            "deficit_in": attrs.get("deficit_in", ""),
            "pause": attrs.get("pause", ""),
            "tempo": attrs.get("tempo", ""),
            "feet_up": attrs.get("feet_up", ""),
            "unilateral": attrs.get("unilateral", ""),
            "from_pins": attrs.get("from_pins", ""),
            "is_competition": "yes" if movement.startswith("Competition") or "comp" in norm_key(display) else "",
            "log_count": total,
            "aliases": " | ".join(aliases),
            "status": "review" if group == "REVIEW" else "auto",
            "notes": "",
        }
        # MERGE-SAFE: if this variant already exists in the CSV, keep the human's
        # curated classification/attributes/status/notes; only refresh log_count
        # and union in any newly-seen alias spellings.
        prior = existing_by_key.get(key)
        if prior:
            for fld in CURATED_FIELDS:
                if prior.get(fld, "") != "":
                    row[fld] = prior[fld]
            row["exercise_id"] = prior["exercise_id"]
            row["display_name"] = prior["display_name"]
            merged_aliases = set(a.strip() for a in (prior.get("aliases") or "").split("|") if a.strip())
            merged_aliases.update(aliases)
            merged_aliases.discard(prior["display_name"])
            row["aliases"] = " | ".join(sorted(merged_aliases))
        rows.append(row)
    rows.sort(key=lambda r: (r["goal_group"], r["movement"], -r["log_count"]))

    cols = ["exercise_id","display_name","goal_group","movement","bar","footwear",
            "grip","box_height_in","deficit_in","pause","tempo","feet_up",
            "unilateral","from_pins","is_competition","log_count","aliases",
            "status","notes"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return rows

if __name__ == "__main__":
    rows = build()
    from collections import Counter as C
    by = C(r["goal_group"] for r in rows)
    print(f"Wrote {len(rows)} canonical variants to {OUT}")
    for g, n in by.most_common():
        print(f"  {g:12s} {n} variants")
    rev = [r for r in rows if r["status"] == "review"]
    print(f"\nNeeds manual review: {len(rev)}")
    for r in rev:
        print("   ", r["display_name"])
