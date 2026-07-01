"""
Exercise dictionary: resolve raw names to canonical variants, and score how
similar two variants are. This is the piece that powers roll-ups and the
"compare to a similar lift a year ago" query.

Load once, use everywhere:

    from trainlog.dictionary import Dictionary
    d = Dictionary.load("data/exercises.csv")
    d.resolve("Chinups")          -> "chinup"          (alias-insensitive)
    d.similarity("14in-pl-box-squat", "16in-pl-box-squat")  -> ~0.93
    d.similarity("14in-pl-box-squat", "pl-squat")           -> ~0.40
    d.rollup("14in-pl-box-squat")  -> "Squat"          (goal_group)
"""
from __future__ import annotations
import csv, re
from dataclasses import dataclass, field
from typing import Optional


def norm_key(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s.replace("wak", "walk").replace("staionary", "stationary")


ATTR_COLS = ["bar", "footwear", "grip", "box_height_in", "deficit_in",
             "pause", "tempo", "feet_up", "unilateral", "from_pins"]


@dataclass
class Exercise:
    exercise_id: str
    display_name: str
    goal_group: str
    movement: str
    attrs: dict = field(default_factory=dict)
    aliases: list = field(default_factory=list)
    status: str = "auto"


class Dictionary:
    def __init__(self, exercises: dict):
        self.by_id = exercises
        self._alias_index = {}
        for ex in exercises.values():
            self._alias_index[norm_key(ex.display_name)] = ex.exercise_id
            self._alias_index[norm_key(ex.exercise_id)] = ex.exercise_id
            for a in ex.aliases:
                self._alias_index[norm_key(a)] = ex.exercise_id

    @classmethod
    def load(cls, path: str) -> "Dictionary":
        exercises = {}
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                attrs = {c: r.get(c, "") for c in ATTR_COLS if r.get(c, "")}
                exercises[r["exercise_id"]] = Exercise(
                    exercise_id=r["exercise_id"],
                    display_name=r["display_name"],
                    goal_group=r["goal_group"],
                    movement=r["movement"],
                    attrs=attrs,
                    aliases=[a.strip() for a in (r.get("aliases") or "").split("|") if a.strip()],
                    status=r.get("status", "auto"),
                )
        return cls(exercises)

    # ---- resolution -------------------------------------------------------
    def resolve(self, raw_name: str) -> Optional[str]:
        """Map any raw spelling to a canonical exercise_id, or None if unknown."""
        return self._alias_index.get(norm_key(raw_name))

    def rollup(self, exercise_id: str) -> Optional[str]:
        ex = self.by_id.get(exercise_id)
        return ex.goal_group if ex else None

    # ---- similarity -------------------------------------------------------
    def similarity(self, a_id: str, b_id: str) -> float:
        """
        1.0  = identical variant
        ~0.7-0.95 = same movement, small attribute differences
        ~0.4 = same goal_group, different movement
        0.0  = unrelated
        """
        a, b = self.by_id.get(a_id), self.by_id.get(b_id)
        if not a or not b:
            return 0.0
        if a_id == b_id:
            return 1.0
        if a.goal_group != b.goal_group:
            return 0.0
        if a.movement != b.movement:
            return 0.4  # same goal, different lift
        # same movement -> start high, penalize per attribute difference
        score = 0.95
        for c in ATTR_COLS:
            av, bv = a.attrs.get(c, ""), b.attrs.get(c, "")
            if av == bv:
                continue
            if c in ("box_height_in", "deficit_in") and av and bv:
                # graduated penalty by inches of difference
                score -= min(0.25, abs(float(av) - float(bv)) * 0.02)
            else:
                score -= 0.08
        return max(0.4, round(score, 3))

    def most_similar(self, exercise_id: str, candidates=None, top=5):
        cands = candidates if candidates is not None else self.by_id.keys()
        scored = [(c, self.similarity(exercise_id, c)) for c in cands if c != exercise_id]
        scored = [s for s in scored if s[1] > 0]
        scored.sort(key=lambda x: -x[1])
        return scored[:top]


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    d = Dictionary.load(os.path.join(here, "data", "exercises.csv"))
    print("resolve('Chinups')      ->", d.resolve("Chinups"))
    print("resolve('Treadmill Wak')->", d.resolve("Treadmill Wak"))
    for a, b in [("14in-pl-box-squat", "16in-pl-box-squat"),
                 ("14in-pl-box-squat", "18in-pl-box-squat"),
                 ("14in-pl-box-squat", "pl-squat"),
                 ("pl-squat", "oly-squat"),
                 ("pl-squat", "conventional-deadlift")]:
        print(f"similarity({a:20s}, {b:22s}) = {d.similarity(a, b)}")
    print("\nmost similar to 14in-pl-box-squat:")
    for cid, sc in d.most_similar("14in-pl-box-squat"):
        print(f"   {sc:.2f}  {cid}")
