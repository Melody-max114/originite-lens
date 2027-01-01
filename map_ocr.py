"""Per-node read-only map OCR. Assumes Arknights is already on the target map.

Pans horizontally using calibrated ADB swipes, saves every screenshot and OCR
result, and measures the badge colour immediately left of each stage code.
This records observations only; report synthesis stays separate.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from fastocr import make_ocr

ROOT = Path(__file__).resolve().parent
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"
DEFAULT_CODE_PATTERN = r"(?:[A-Z]+)?\d+-\d+|TR-\d+|S\d+-.+|EG-\d+|END\d+-\d+"


def adb(*args: str) -> bytes:
    return subprocess.check_output([ADB, "-s", DEVICE, *args], timeout=20)


def shot(path: Path) -> bytes:
    b = adb("exec-out", "screencap", "-p")
    path.write_bytes(b)
    return b


def measure(im: np.ndarray, box) -> dict:
    x0 = round(min(p[0] for p in box)); y0 = round(min(p[1] for p in box))
    x1 = round(max(p[0] for p in box)); y1 = round(max(p[1] for p in box))
    if x0 < 25:
        return {"blue_ratio": 0.0, "bright_lowsat_ratio": 0.0, "red_ratio": 0.0}
    # Badge sits to the left of the white stage-code plate.
    roi = im[max(0, y0 - 18):min(im.shape[0], y1 + 22), max(0, x0 - 140):max(0, x0 - 20)]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV); H, S, V = cv2.split(hsv)
    total = max(1, roi.shape[0] * roi.shape[1])
    blue = int(((H >= 85) & (H <= 118) & (S >= 115) & (V >= 140)).sum())
    bright = int(((S <= 55) & (V >= 185)).sum())
    red = int((((H <= 15) | (H >= 170)) & (S >= 110) & (V >= 110)).sum())
    return {"blue_ratio": round(blue / total, 4), "bright_lowsat_ratio": round(bright / total, 4), "red_ratio": round(red / total, 4)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--pans", type=int, default=8)
    ap.add_argument("--direction", choices=("forward", "rewind"), default="forward",
                    help="forward: short pan towards later stages; rewind: short pan towards earlier stages")
    ap.add_argument("--step", type=int, default=0, help="finger travel in pixels; defaults 600 forward / 760 rewind")
    ap.add_argument("--keep-open", action="store_true", help="map is already open with no stage panel; do not send Back")
    ap.add_argument("--to-left", action="store_true", help="before scanning, short-rewind until clamped at the left edge")
    ap.add_argument("--stable-stop", type=int, default=2, help="stop after this many identical clamped pages; 0 disables")
    ap.add_argument("--code-pattern", default=DEFAULT_CODE_PATTERN,
                    help="regex for stage codes (fullmatch); change for event codes like SV-1 / SV-EX-1")
    ap.add_argument("--settle", type=float, default=1.0, help="seconds to wait after a swipe (speed knob)")
    a = ap.parse_args(); out = ROOT / "maps" / a.tag; out.mkdir(parents=True, exist_ok=True)
    code_re = re.compile(a.code_pattern)

    def stage_code(text: str) -> str:
        return re.sub(r"\s+", "", text.strip())

    ocr = make_ocr(); observations = {}; pages = []
    # Close any open stage panel. Caller can skip this when already on the map.
    if not a.keep_open:
        adb("shell", "input", "keyevent", "4"); time.sleep(0.9)
    def rewind_once():
        adb("shell", "input", "swipe", "480", "360", str(480 + (a.step or 760)), "360", "520")
        time.sleep(a.settle)

    def forward_once():
        adb("shell", "input", "swipe", "1600", "360", str(1600 - (a.step or 600)), "360", "520")
        time.sleep(a.settle)

    if a.to_left:
        # A short rewind is idempotent when the map is already clamped left.
        # Do not use a long swipe here: it has skipped 9 nodes in live testing.
        prev_small = None
        for k in range(8):
            rewind_once()
            probe = out / "_rewind_probe.png"
            shot(probe)
            im2 = cv2.imdecode(np.frombuffer(probe.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
            small = cv2.resize(im2, (320, 180)).astype(np.int16)
            if prev_small is not None:
                diff = float(np.abs(small - prev_small).mean())
                if diff < 10:
                    print(f"LEFT-CLAMP after {k + 1} rewinds (diff {diff:.1f})", flush=True)
                    break
            prev_small = small
    stable = 0; previous_codes = None
    checkpoint = out / "observations.json"
    pool = ThreadPoolExecutor(max_workers=1)

    def capture_and_submit(i):
        png = out / f"pan_{i:02d}.png"; raw = shot(png)
        return png, raw, pool.submit(ocr, str(png))

    png, raw, fut = capture_and_submit(0)
    for i in range(a.pans):
        # Overlap OCR of page i with the swipe + screenshot for page i+1.
        nxt = None
        if i + 1 < a.pans:
            (forward_once if a.direction == "forward" else rewind_once)()
            nxt = capture_and_submit(i + 1)
        result, _ = fut.result()
        im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        rows = []
        for box, text, score in result or []:
            rows.append({"text": text, "score": round(float(score), 3), "box": [[round(float(v), 1) for v in p] for p in box]})
            code = stage_code(text)
            if not code_re.fullmatch(code):
                continue
            if round(min(p[0] for p in box)) < 25:
                continue
            # Filter tiny low-confidence false OCR; preserve all candidates for review.
            m = measure(im, box)
            obs = {"code": code, "page": i, "ocr_score": round(float(score), 3), **m}
            prev = observations.get(code)
            if prev is None or m["blue_ratio"] > prev["blue_ratio"]:
                observations[code] = obs
        pages.append({"page": i, "file": png.name, "rows": rows})
        seen_here = sorted({stage_code(r["text"]) for r in rows if code_re.fullmatch(stage_code(r["text"]))})
        print(f"PAN {i:02d} seen={seen_here} " + " ".join(f"{x['code']}[B{observations[x['code']]['blue_ratio']:.2f} R{observations[x['code']]['red_ratio']:.2f}]" for x in observations.values() if x["page"] == i), flush=True)
        # Checkpoint after every page. An OCR exception or operator interruption
        # can no longer lose the pages already analysed.
        tmp = out / "observations.json.tmp"
        tmp.write_text(json.dumps({"version": 2, "direction": a.direction, "step": a.step or (600 if a.direction == "forward" else 760), "observations": observations, "pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, checkpoint)
        if previous_codes == seen_here and seen_here:
            stable += 1
        else:
            stable = 0
        previous_codes = seen_here
        if a.stable_stop and stable >= a.stable_stop:
            print(f"STOP stable/clamped for {stable} consecutive pages", flush=True)
            break
        if nxt is not None:
            png, raw, fut = nxt
    pool.shutdown()
    print("SAVED", out, "unique", len(observations))


if __name__ == "__main__":
    main()
