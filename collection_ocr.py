"""Read-only inventory of Arknights' built-in collection completion cards.

Uses only ADB screenshots/swipes and local RapidOCR.  The screenshots are kept
as evidence; OCR errors are never turned into a claimed in-game state.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parent
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"


def adb(*args: str, timeout: int = 20) -> bytes:
    return subprocess.check_output([ADB, "-s", DEVICE, *args], timeout=timeout)


def screenshot(path: Path) -> None:
    path.write_bytes(adb("exec-out", "screencap", "-p"))


def swipe_down() -> None:
    # Finger moves upward, so the list scrolls towards later entries.
    adb("shell", "input", "swipe", "1280", "1120", "1280", "390", "520")
    time.sleep(1.4)


def normalized_rows(result: list) -> list[dict]:
    rows = []
    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        rows.append(
            {
                "text": text,
                "score": round(float(score), 4),
                "x": round(min(xs)),
                "y": round(min(ys)),
                "w": round(max(xs) - min(xs)),
                "h": round(max(ys) - min(ys)),
            }
        )
    return sorted(rows, key=lambda r: (r["y"], r["x"]))


def fractions_from_rows(rows: list[dict]) -> list[dict]:
    """Join OCR fragments that share a baseline, then extract a/b."""
    # OCR returns e.g. '45/' and '/51' as separate fragments occasionally.
    lines: list[list[dict]] = []
    for r in sorted(rows, key=lambda r: (r["y"], r["x"])):
        for line in lines:
            if abs(line[0]["y"] - r["y"]) <= 14:
                line.append(r)
                break
        else:
            lines.append([r])
    found = []
    for line in lines:
        line.sort(key=lambda r: r["x"])
        for a, b in zip(line, line[1:] + [None]):
            m = re.fullmatch(r"\s*(\d{1,4})\s*/\s*(\d{1,4})\s*", a["text"])
            if m:
                got, out_of = map(int, m.groups())
                if 0 <= got <= out_of <= 5000:
                    found.append({"got": got, "total": out_of, "x": a["x"], "y": a["y"], "text": a["text"]})
    # If a complete fraction is in one OCR box, don't include nearby fragments twice.
    found.sort(key=lambda x: (x["y"], x["x"]))
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=14)
    ap.add_argument("--tag", default=time.strftime("%Y%m%d-%H%M%S"))
    args = ap.parse_args()
    out = ROOT / "overview" / args.tag
    out.mkdir(parents=True, exist_ok=True)
    ocr = RapidOCR()
    screens = []
    for i in range(args.pages):
        png = out / f"page_{i:02d}.png"
        screenshot(png)
        result, _ = ocr(str(png))
        rows = normalized_rows(result)
        fracs = fractions_from_rows(rows)
        (out / f"page_{i:02d}.ocr.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        screens.append({"page": i, "file": png.name, "fractions": fracs, "texts": rows})
        print(f"PAGE {i:02d} fractions={len(fracs)} " + " ".join(f"{x['text']}@({x['x']},{x['y']})" for x in fracs), flush=True)
        if i + 1 < args.pages:
            swipe_down()
    (out / "screens.json").write_text(json.dumps(screens, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SAVED {out}")


if __name__ == "__main__":
    main()
