#!/usr/bin/env python3
"""
Build a self-contained interactive analytics dashboard (data/Dashboard.html).

Reads the canonical CSVs, computes metrics, embeds them as JSON, and renders
charts with Chart.js (CDN). Open the HTML in any browser; re-run to refresh.
"live" = regenerated on demand from the canonical store (local files).

Usage:  TT_ROOT=<proj> python build_dashboard.py
"""
import os, json, datetime as dt
import pandas as pd

ROOT = os.environ.get("TT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRENGTH = ["Squat", "Bench", "Deadlift", "UB Pull", "Core"]
MAIN_MOVES = {"Competition Squat": "Squat", "Bench Press": "Bench",
              "Conventional Deadlift": "Conv DL", "Sumo Deadlift": "Sumo DL",
              "Overhead Press": "OHP"}
# strength-goal progress should come only from these main lifts, not accessories
GOAL_MOVES = {"Squat": ["Competition Squat"], "Bench": ["Bench Press"],
              "Deadlift": ["Conventional Deadlift", "Sumo Deadlift"]}
MAX_PLAUSIBLE_LB = 1000   # anything above is a historical parse error


def load():
    ex = pd.read_csv(os.path.join(ROOT, "data", "exercises.csv"))
    mv = dict(zip(ex["exercise_id"], ex["movement"]))
    frames = []
    for name in ("sets.csv", "sets_historical.csv"):
        p = os.path.join(ROOT, "data", name)
        if os.path.exists(p):
            d = pd.read_csv(p)
            if "parse_confidence" in d.columns:
                d = d[d["parse_confidence"].isin(["ok"])]
            frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for c in ("volume", "est_1rm", "reps", "weight"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    bad = (df["reps"] > 12) | (df["reps"] < 1) | (df["weight"] > MAX_PLAUSIBLE_LB)
    df.loc[bad, "est_1rm"] = pd.NA
    df.loc[df["volume"] > MAX_PLAUSIBLE_LB * 60, "volume"] = pd.NA
    df = df[df["goal_group"].notna() & ~df["goal_group"].isin(["skip", "Activity", "REVIEW", ""])]
    df["movement"] = df["exercise_id"].map(mv)
    df = df[df["date"].notna()]
    df["month"] = df["date"].dt.to_period("M").astype(str)
    return df


def compute(df):
    vol = (df[df["goal_group"].isin(STRENGTH) & df["volume"].notna()]
           .pivot_table(index="month", columns="goal_group", values="volume", aggfunc="sum")
           .reindex(columns=STRENGTH).fillna(0).round(0))
    volume = {"labels": list(vol.index), "series": {g: vol[g].tolist() for g in STRENGTH if g in vol}}
    e1rm = {}
    for mvmt, label in MAIN_MOVES.items():
        s = df[(df["movement"] == mvmt) & df["est_1rm"].notna()]
        if s.empty:
            continue
        g = s.groupby("month")["est_1rm"].max().round(1)
        e1rm[label] = {"labels": list(g.index), "values": g.tolist()}
    goals = pd.read_csv(os.path.join(ROOT, "data", "goals.csv"))
    gp = []
    for _, gr in goals.iterrows():
        if gr["metric"] != "est_1rm":
            continue
        grp = gr.get("goal_group")
        moves = GOAL_MOVES.get(grp)
        sub = df[df["movement"].isin(moves)] if moves else df[df["goal_group"] == grp]
        cur = round(sub["est_1rm"].max(), 1) if not sub["est_1rm"].dropna().empty else 0
        gp.append({"goal": gr["title"], "current": cur, "target": int(gr["target_value"]),
                   "pct": round(100 * cur / gr["target_value"]) if cur else 0})
    return volume, e1rm, gp


HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Training Analytics</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
 :root{--bg:#0f1420;--card:#18202f;--ink:#e8edf5;--mut:#93a1b5;}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font:15px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif;padding:28px}
 h1{margin:0 0 2px} .sub{color:var(--mut);margin-bottom:22px;font-size:13px}
 .grid{display:grid;gap:18px;grid-template-columns:1fr}
 .card{background:var(--card);border:1px solid #232d40;border-radius:12px;padding:18px}
 h2{font-size:15px;margin:0 0 12px;font-weight:600}
 .goal{margin:10px 0} .goal .row{display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px}
 .bar{height:12px;background:#232d40;border-radius:6px;overflow:hidden}
 .bar > i{display:block;height:100%;border-radius:6px;background:linear-gradient(90deg,#4f8cff,#38d39f)}
 .bar.done > i{background:linear-gradient(90deg,#38d39f,#2fbf71)}
 .mut{color:var(--mut)}
</style></head><body>
<h1>Training Analytics</h1><div class="sub">__RANGE__ · generated __GEN__</div>
<div class="grid">
 <div class="card"><h2>Goal progress (estimated 1RM vs standards)</h2><div id="goals"></div></div>
 <div class="card"><h2>Monthly training volume by group (lb)</h2><canvas id="vol" height="110"></canvas></div>
 <div class="card"><h2>Estimated 1RM by month — main lifts</h2><canvas id="e1rm" height="110"></canvas></div>
</div>
<script>
const VOL=__VOL__, E1RM=__E1RM__, GOALS=__GOALS__;
const PAL=['#4f8cff','#38d39f','#ffb347','#ff6b6b','#b592ff','#4dd0e1'];
Chart.defaults.color='#93a1b5'; Chart.defaults.borderColor='#232d40';
document.getElementById('goals').innerHTML = GOALS.map(g=>{
  const pct=Math.min(100,g.pct), done=g.pct>=100;
  return `<div class="goal"><div class="row"><span>${g.goal}</span>
    <span class="mut">${g.current} / ${g.target} (${g.pct}%)</span></div>
    <div class="bar ${done?'done':''}"><i style="width:${pct}%"></i></div></div>`;
}).join('');
new Chart(vol,{type:'bar',data:{labels:VOL.labels,
  datasets:Object.keys(VOL.series).map((k,i)=>({label:k,data:VOL.series[k],
    backgroundColor:PAL[i%PAL.length]}))},
  options:{responsive:true,scales:{x:{stacked:true},y:{stacked:true}},
    plugins:{legend:{position:'bottom'}}}});
const allMonths=[...new Set([].concat(...Object.values(E1RM).map(s=>s.labels)))].sort();
new Chart(e1rm,{type:'line',data:{labels:allMonths,
  datasets:Object.keys(E1RM).map((k,i)=>{const m=Object.fromEntries(E1RM[k].labels.map((l,j)=>[l,E1RM[k].values[j]]));
    return{label:k,data:allMonths.map(mo=>m[mo]??null),borderColor:PAL[i%PAL.length],
      backgroundColor:PAL[i%PAL.length],spanGaps:true,tension:.3,pointRadius:2};})},
  options:{responsive:true,plugins:{legend:{position:'bottom'}}}});
</script></body></html>"""


def build():
    df = load()
    volume, e1rm, gp = compute(df)
    rng = f"{df['date'].min().date()} to {df['date'].max().date()} · {len(df):,} sets"
    html = (HTML.replace("__VOL__", json.dumps(volume)).replace("__E1RM__", json.dumps(e1rm))
            .replace("__GOALS__", json.dumps(gp)).replace("__RANGE__", rng)
            .replace("__GEN__", dt.date.today().isoformat()))
    out = os.path.join(ROOT, "data", "Dashboard.html")
    with open(out, "w") as f:
        f.write(html)
    return out, rng, gp


if __name__ == "__main__":
    out, rng, gp = build()
    print(f"wrote {out}\n  range: {rng}")
    for x in gp:
        print(f"  {x['goal']}: {x['current']} / {x['target']} = {x['pct']}%")
