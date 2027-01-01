"""Merge overlapping map passes and produce a conservative per-node table.

Only the cyan-blue badge classification is automated, because it was directly
calibrated on this account. Anything else is 'review', never silently called
uncleared. Coverage is reported separately from recognition.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BLUE_MIN = 0.15


def merge(tags: list[str]) -> dict:
    merged = {}
    provenance = {}
    for tag in tags:
        p = ROOT / "maps" / tag / "observations.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        for code, obs in d["observations"].items():
            provenance.setdefault(code, []).append({"run": tag, **obs})
            if code not in merged or obs["blue_ratio"] > merged[code]["blue_ratio"]:
                merged[code] = {"code": code, **obs}
    rows = []
    for code in sorted(merged):
        o = merged[code]
        badge = "blue_normal_3star" if o["blue_ratio"] >= BLUE_MIN else "review"
        rows.append({"code": code, "badge": badge, "blue_ratio": o["blue_ratio"],
                     "red_ratio": o["red_ratio"], "seen_in": [x["run"] for x in provenance[code]]})
    return {"rows": rows, "provenance": provenance}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tags", nargs="+", required=True)
    ap.add_argument("--expected", nargs="*", default=[])
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    result = merge(a.tags)
    seen = {r["code"] for r in result["rows"]}
    missing = sorted(set(a.expected) - seen)
    result["coverage"] = {"observed": len(seen), "expected": len(a.expected) or None,
                          "missing": missing, "complete": not missing if a.expected else None}
    Path(a.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("coverage", result["coverage"])
    for r in result["rows"]:
        print(f"{r['code']:<7} {r['badge']:<20} blue={r['blue_ratio']:.3f} red={r['red_ratio']:.3f}")
    if missing:
        raise SystemExit("INCOMPLETE COVERAGE — do not finalize chapter totals")


if __name__ == "__main__":
    main()
