"""Scroll a vertical stage list (叙拉古人 style), OCR codes, measure the blue
hex badge to the left of each code. Saves pages under maps/<tag>/page_NN.png.

Usage: list_scan.py --tag si-normal-list --pattern 'IS-(?:(?:EX|ST|TR|S)-)?\\d+'
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from fastocr import make_ocr

ROOT = Path(__file__).resolve().parent
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"


def shot(path: Path) -> None:
    raw = subprocess.check_output([ADB, "-s", DEVICE, "exec-out", "screencap", "-p"], timeout=20)
    path.write_bytes(raw)


def swipe_up() -> None:
    # left list column; keep x within the list (about 100..500 at 2560 wide)
    subprocess.check_call([ADB, "-s", DEVICE, "shell", "input", "swipe", "320", "1150", "320", "420", "500"])
    time.sleep(0.9)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--pattern", required=True)
    ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--swipe-x", type=int, default=320)
    a = ap.parse_args()
    out = ROOT / "maps" / a.tag
    out.mkdir(parents=True, exist_ok=True)
    pat = re.compile(a.pattern)
    ocr = make_ocr()
    known: dict[str, dict] = {}
    prev: set[str] = set()
    same = 0
    for i in range(a.pages):
        png = out / f"page_{i:02d}.png"
        shot(png)
        im = cv2.imdecode(np.frombuffer(png.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        res, _ = ocr(str(png))
        here = {}
        for box, text, score in res or []:
            t = re.sub(r"\s+", "", text).strip()
            if not pat.fullmatch(t):
                continue
            xs = [q[0] for q in box]; ys = [q[1] for q in box]
            x0 = min(xs); y0 = min(ys); y1 = max(ys)
            roi = im[max(0, int(y0) - 20):min(im.shape[0], int(y1) + 20),
                     max(0, int(x0) - 150):max(0, int(x0) - 20)]
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV); H, S, V = cv2.split(hsv)
            total = max(1, roi.shape[0] * roi.shape[1])
            blue = int(((H >= 85) & (H <= 118) & (S >= 115) & (V >= 140)).sum())
            ratio = round(blue / total, 3)
            here[t] = max(here.get(t, 0), ratio)
            prevrec = known.get(t)
            if prevrec is None or ratio > prevrec["blue_ratio"]:
                known[t] = {"code": t, "blue_ratio": ratio, "page": i}
        print(f"PAGE {i:02d} " + " ".join(f"{k}:{v:.3f}" for k, v in sorted(here.items())), flush=True)
        if set(here) == prev and here:
            same += 1
        else:
            same = 0
        prev = set(here)
        if same >= 1 and i > 0:
            print("STOP repeated page")
            break
        swipe_up()
    (out / "observations.json").write_text(json.dumps(
        {"observations": known, "pattern": a.pattern}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SAVED", out, "unique", len(known))


if __name__ == "__main__":
    main()
