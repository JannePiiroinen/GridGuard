"""gg-measure: the pitch's numbers from the database and a person's labels (decisions T32, T38; backlog P-20).

- False alarms: the unexplained findings that reached a person, each judged by a person (`data/labels/findings_*.json`),
  per 100 km of line for the window the findings were measured over. A rate keeps its period: it is never converted
  to a month or a year the engine did not measure (LESSONS 28.11.).
- Detection share: of the forest-use declarations a person marked as felled between the summers
  (`data/labels/harvests_*.json`), the share the engine raised as a change, with a Wilson 95% interval and the sample.

    uv run python -m ggengine.measure data/labels/findings_2026-11-28.json [data/labels/harvests_2026-11-28.json]
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """The Wilson score interval of k successes in n, as shares; None for an empty sample."""
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def per_100km(n: int, km: float) -> float:
    return round(n / km * 100.0, 1)


def false_alarms(labels: dict, km: float) -> dict:
    """Counts and rates per 100 km of the findings that reached a person, for the labels' window."""
    f = labels["findings"]
    false = [x for x in f if x["label"] == "false_alarm"]
    real = [x for x in f if x["label"] == "real"]
    queued_false = [x for x in false if x["in_queue"]]
    return {
        "window": labels["window"], "km": round(km, 1), "findings": len(f), "real": len(real),
        "false_alarms": len(false), "false_alarms_still_in_queue": len(queued_false),
        "false_alarms_dropped_by_later_passes": len(false) - len(queued_false),
        "per_100km_in_window": {"findings": per_100km(len(f), km), "false_alarms": per_100km(len(false), km),
                                "false_alarms_still_in_queue": per_100km(len(queued_false), km),
                                "real": per_100km(len(real), km)},
        "share_real": round(len(real) / len(f), 3) if f else None,
        "judged_by": labels["judged_by"], "how": labels["how"],
    }


def detection(felled: list[int], detected: set[int]) -> dict:
    """The share of the felled declarations the engine raised, with its interval."""
    k = sum(1 for e in felled if e in detected)
    ci = wilson(k, len(felled))
    return {"felled": len(felled), "detected": k, "share": round(k / len(felled), 3) if felled else None,
            "wilson_95": [round(ci[0], 3), round(ci[1], 3)] if ci else None,
            "missed_exp_ids": sorted(e for e in felled if e not in detected)}


DETECTED_SQL = """
SELECT DISTINCT x.exp_id
FROM explainer x
JOIN event e ON NOT e.simulated AND e.state IN ('explained', 'unexplained')
LEFT JOIN observation o ON o.obs_id = e.obs_id
WHERE x.exp_id = ANY(%(ids)s)
  AND (e.exp_id = x.exp_id OR (o.geom IS NOT NULL AND ST_Intersects(o.geom, x.geom)))
"""


def main() -> None:
    import psycopg

    findings_path = Path(sys.argv[1])
    harvests_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        km = conn.execute("SELECT sum(ST_Length(geom)) / 1000.0 FROM span").fetchone()[0]
        out = {"false_alarms": false_alarms(json.loads(findings_path.read_text()), km)}
        if harvests_path:
            h = json.loads(harvests_path.read_text())
            felled = [d["exp_id"] for d in h["declarations"] if d["felled"]]
            ids = [d["exp_id"] for d in h["declarations"]]
            detected = {r[0] for r in conn.execute(DETECTED_SQL, {"ids": ids}).fetchall()}
            out["detection"] = {**detection(felled, detected), "declarations_looked_at": len(ids),
                                "judged_by": h["judged_by"], "how": h["how"]}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
