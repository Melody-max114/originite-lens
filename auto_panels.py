r"""Batch-open the visible stage panels, measure their star row, go back.

Replaces N separate ui_probe.py invocations: RapidOCR is loaded once per run.

Usage:
  python auto_panels.py --pattern 'PV-(?:EX|S)-\d+' --tag pv
  python auto_panels.py --pattern '...' --tag si --exclude IS-EX-3,IS-EX-4

Classification (same heuristic used all along):
  cyan >= 8000 and white >= 5000 -> both (normal 3-star + raid cleared)
  cyan >= 8000 and white < 5000 -> normal_only (raid not cleared)
  cyan == 0 -> not_cleared
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR
from fastocr import make_ocr

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"


def screencap(out: Path) -> None:
    raw = subprocess.check_output([ADB, "-s", DEVICE, "exec-out", "screencap", "-p"], timeout=20)
    out.write_bytes(raw)


def measure(png: Path) -> tuple[int, int]:
    im = Image.open(png).convert("RGB")
    a = np.asarray(im.crop((1900, 110, 2560, 330))).astype(int)
    cyan = int(((a[:, :, 2] > 150) & (a[:, :, 1] > 150) & (a[:, :, 0] < 100)).sum())
    white = int((a.min(axis=2) > 180).sum())
    return cyan, white


def classify(cyan: int, white: int) -> str:
    if cyan == 0:
        return "not_cleared"
    if cyan >= 8000:
        return "both" if white >= 5000 else "normal_only"
    return "review"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pattern", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--exclude", default="")
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--wait", type=float, default=1.0)
    ap.add_argument("--back-wait", type=float, default=0.5)
    a = ap.parse_args()
    t0 = time.time()
    pat = re.compile(a.pattern)
    exclude = {x.strip() for x in a.exclude.split(",") if x.strip()}
    tmp = SHOTS / "_auto_now.png"
    screencap(tmp)
    ocr = make_ocr()
    res, _ = ocr(str(tmp))
    found: dict[str, tuple[int, int]] = {}
    for box, text, score in res or []:
        code = re.sub(r"\s+", "", text).strip()
        if pat.fullmatch(code) and code not in exclude and code not in found:
            found[code] = (round(sum(p[0] for p in box) / 4), round(sum(p[1] for p in box) / 4))
    print("visible:", list(found), flush=True)
    results = {}
    codes = list(found)[: a.max]
    for idx, code in enumerate(codes):
        if code not in found:
            print(f"SKIP {code} (not visible after back)", flush=True)
            continue
        cx, cy = found[code]
        subprocess.run([ADB, "-s", DEVICE, "shell", "input", "tap", str(cx), str(cy)], timeout=20)
        time.sleep(a.wait)
        png = SHOTS / f"event_{a.tag}_{code.replace('-', '_')}_panel.png"
        screencap(png)
        cyan, white = measure(png)
        kind = classify(cyan, white)
        print(f"PANEL {code} cyan={cyan} white={white} -> {kind}", flush=True)
        results[code] = {"cyan": cyan, "white": white, "class": kind, "shot": png.name}
        subprocess.run([ADB, "-s", DEVICE, "shell", "input", "keyevent", "4"], timeout=20)
        time.sleep(a.back_wait)
        if idx + 1 < len(codes):
            # The map may re-centre after closing a panel, so relocalise the rest.
            screencap(tmp)
            res, _ = ocr(str(tmp))
            found = {}
            for box, text, score in res or []:
                c = re.sub(r"\s+", "", text).strip()
                if pat.fullmatch(c) and c not in exclude and c not in found:
                    found[c] = (round(sum(p[0] for p in box) / 4), round(sum(p[1] for p in box) / 4))
            print("visible after back:", list(found), flush=True)
    out = ROOT / "maps" / f"panels_{a.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    old = {}
    if out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8")).get("results", {})
        except Exception:
            old = {}
    old.update(results)
    out.write_text(json.dumps({"pattern": a.pattern, "results": old}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", out, "elapsed", round(time.time() - t0, 1), "s")


if __name__ == "__main__":
    main()
