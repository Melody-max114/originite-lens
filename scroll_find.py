r"""Scroll the 乐章收录 list and report where target titles appear.

Usage: python scroll_find.py "画中人,将进酒,源石尘行动"
Assumes the list is currently open. First scrolls to the top, then pages down.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image
from fastocr import make_ocr

ROOT = Path(__file__).resolve().parent
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEV = "127.0.0.1:16384"


def swipe(x1, y1, x2, y2, ms=500):
    subprocess.run([ADB, "-s", DEV, "shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(ms)], timeout=20)


def shot(p):
    raw = subprocess.check_output([ADB, "-s", DEV, "exec-out", "screencap", "-p"], timeout=20)
    Path(p).write_bytes(raw)
    return raw


def main():
    targets = [t.strip() for t in sys.argv[1].split(",") if t.strip()]
    ocr = make_ocr()
    tmp = ROOT / "shots" / "_scroll_find.png"
    # to top: swipe down repeatedly
    for i in range(18):
        swipe(1300, 300, 1300, 1000, 350)
        time.sleep(0.25)
    time.sleep(0.6)
    prev = None
    for step in range(40):
        shot(tmp)
        res, _ = ocr(str(tmp))
        texts = " | ".join(x[1].replace(" ", "") for x in (res or []))
        hits = [t for t in targets if t in texts]
        print(f"STEP {step} hits={hits} :: {texts[:260]}", flush=True)
        if hits:
            Image.open(tmp).save(ROOT / "shots" / f"overview_find_{step}.png")
        if texts == prev:
            print("BOTTOM?", flush=True)
            break
        if step >= 14:
            print("STEP-LIMIT", flush=True)
            break
        prev = texts
        swipe(1300, 1000, 1300, 350, 500)
        time.sleep(0.7)


if __name__ == "__main__":
    main()
