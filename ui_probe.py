"""Screenshot the connected MuMu device + print OCR text with centres.

Read-only helper for exploration. Usage: ui_probe.py <out-png> [--no-ocr]
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"
ROOT = Path(__file__).resolve().parent


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("usage: ui_probe.py <out-png> [--no-ocr]")
    out = Path(sys.argv[1])
    if not out.is_absolute():
        out = ROOT / "shots" / out
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output([ADB, "-s", DEVICE, "exec-out", "screencap", "-p"], timeout=20)
    out.write_bytes(raw)
    print("SHOT", out, len(raw))
    if "--no-ocr" in sys.argv:
        return
    from fastocr import make_ocr

    ocr = make_ocr()
    result, _ = ocr(str(out))
    for box, text, score in result or []:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        print(f"{round(sum(xs)/4):>5},{round(sum(ys)/4):>5}  {float(score):.2f}  {text}")


if __name__ == "__main__":
    main()
