#!/usr/bin/env python
"""One-process, menu-driven 源石 scanner.

Replaces the old "many one-off tool calls" loop:
  python autoscan.py flow --title 墟 --pattern 'AT-(?:(?:EX|ST|TR|P|S|MO)-)?\\d+' --tag at \
         --tabs "xy:2197,1383" "xy:2412,1383"

  python autoscan.py scan-map --tag at-tab1 --pattern '...'   # 只扫当前地图
  python autoscan.py panels   --tag at --pattern '...'          # 只点当前屏可见面板

Everything runs in ONE Python process with ONE RapidOCR instance.  Screenshots
stay in memory except when saved as evidence.  map scan is pipelined (OCR of
page i runs while page i+1 is swiped + captured) and the left-clamp uses a
low-res image diff instead of OCR.

flow assumes the game is showing the 乐章收录 list.  Steps:
  find title by OCR -> tap card -> wait -> tap 进入活动 -> map
  -> scan_map(tag-tab1) -> check visible panels -> for each --tabs spec:
     tap -> if 尚未解锁 report -> else scan_map(tag-tabN) + panels
  -> back to list (80,65 twice)
Tab specs: "xy:X,Y" (literal screen coords) or "text:某页签文字".
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
MAPS = ROOT / "maps"
ADB = r"E:\Games\MuMuPlayer\nx_main\adb.exe"
DEVICE = "127.0.0.1:16384"
from fastocr import make_ocr  # noqa: E402
from mumucap import NemuCapture, save_png  # noqa: E402

_NEMU = None


def adb(*args: str, timeout: int = 20) -> bytes:
    return subprocess.check_output([ADB, "-s", DEVICE, *args], timeout=timeout)


def tap(x: int, y: int) -> None:
    if _NEMU is not None:
        _NEMU.tap(x, y)
    else:
        adb("shell", "input", "tap", str(x), str(y))


def swipe(x1: int, y1: int, x2: int, y2: int, ms: int = 500) -> None:
    adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(ms))


def back() -> None:
    adb("shell", "input", "keyevent", "4")


def norm(t: str) -> str:
    return re.sub(r"\s+", "", t)


def measure_map(im: np.ndarray, box) -> dict:
    """same badge colour measurement as map_ocr.py"""
    x0 = round(min(p[0] for p in box)); y0 = round(min(p[1] for p in box))
    x1 = round(max(p[0] for p in box)); y1 = round(max(p[1] for p in box))
    if x0 < 25:
        return {"blue_ratio": 0.0, "bright_lowsat_ratio": 0.0, "red_ratio": 0.0}
    roi = im[max(0, y0 - 18):min(im.shape[0], y1 + 22), max(0, x0 - 140):max(0, x0 - 20)]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV); H, S, V = cv2.split(hsv)
    total = max(1, roi.shape[0] * roi.shape[1])
    blue = int(((H >= 85) & (H <= 118) & (S >= 115) & (V >= 140)).sum())
    bright = int(((S <= 55) & (V >= 185)).sum())
    red = int((((H <= 15) | (H >= 170)) & (S >= 110) & (V >= 110)).sum())
    return {"blue_ratio": round(blue / total, 4), "bright_lowsat_ratio": round(bright / total, 4),
            "red_ratio": round(red / total, 4)}


def panel_measure(png: Path) -> tuple[int, int]:
    from PIL import Image
    a = np.asarray(Image.open(png).convert("RGB").crop((1900, 110, 2560, 330))).astype(int)
    cyan = int(((a[:, :, 2] > 150) & (a[:, :, 1] > 150) & (a[:, :, 0] < 100)).sum())
    white = int((a.min(axis=2) > 180).sum())
    return cyan, white


def classify(cyan: int, white: int) -> str:
    if cyan == 0:
        return "not_cleared"
    if cyan >= 8000:
        return "both" if white >= 5000 else "normal_only"
    return "review"


def frames_same(raw1: bytes, raw2: bytes) -> bool:
    """low-res grayscale diff — used to recognise an unchanged (locked) tab screen"""
    def small(raw):
        if isinstance(raw, (bytes, bytearray)):
            im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
        else:
            im = cv2.cvtColor(raw, cv2.COLOR_BGR2GRAY)
        return cv2.resize(im, (160, 90)).astype(np.int16)
    return float(np.abs(small(raw1) - small(raw2)).mean()) < 2.0


class Scanner:
    def __init__(self):
        global _NEMU
        self.cap = NemuCapture()
        _NEMU = self.cap
        self.ocr = make_ocr()
        self.t0 = time.time()
        self.last_rows = []

    # ---------- observation ----------
    def grab(self) -> np.ndarray:
        return self.cap.grab()

    def ocr_raw(self, raw):
        if isinstance(raw, (bytes, bytearray)):
            im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        else:
            im = raw
        res, _ = self.ocr(im)
        return im, (res or [])

    def screen(self, save: str | None = None):
        im = self.grab()
        if save:
            save_png(im, SHOTS / save)
        return self.ocr_raw(im)

    def wait_change(self, before, timeout=2.0, settle=0.12):
        """poll the (now 10ms) native capture until the screen changes, then settle."""
        t0 = time.time()
        while time.time() - t0 < timeout:
            im = self.cap.grab()
            if not frames_same(before, im):
                time.sleep(settle)
                return im
            time.sleep(0.02)
        return None

    def wait_still(self, timeout=1.5, quiet=0.25):
        """after a screen change: wait until screenshots stop changing (cheap polls)."""
        last = self.cap.grab(); t0 = time.time(); t_last = time.time()
        while time.time() - t0 < timeout:
            im = self.cap.grab()
            if frames_same(last, im):
                if time.time() - t_last >= quiet:
                    return im
            else:
                last = im; t_last = time.time()
            time.sleep(0.02)
        return last

    def texts(self, res) -> list[str]:
        return [norm(x[1]) for x in res]

    def find(self, res, needle: str):
        """first OCR box whose normalized text contains needle"""
        n = norm(needle)
        for box, text, score in res:
            if n in norm(text):
                cx = round(sum(p[0] for p in box) / 4); cy = round(sum(p[1] for p in box) / 4)
                return cx, cy
        return None

    # ---------- map scanning ----------
    def scan_map(self, tag: str, pattern: str, pans: int = 16, settle: float = 0.35,
                 to_left: bool = True, pans_step: int = 600) -> dict:
        out = MAPS / tag; out.mkdir(parents=True, exist_ok=True)
        pat = re.compile(pattern)
        obs: dict = {}; pages: list = []
        pool = ThreadPoolExecutor(max_workers=1)

        def shot(path):
            im = self.grab(); save_png(im, path); return im

        def submit(i):
            p = out / f"pan_{i:02d}.png"; im = shot(p)
            return p, im, pool.submit(self.ocr, im)

        def rewind(step=760):
            swipe(480, 360, 480 + step, 360, 300); time.sleep(settle)

        def forward():
            swipe(1600, 360, 1600 - pans_step, 360, 300); time.sleep(settle)

        if to_left:
            prev = None; probe = out / "_rewind_probe.png"
            for k in range(8):
                rewind()
                im = shot(probe)
                im2 = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
                small = cv2.resize(im2, (320, 180)).astype(np.int16)
                if prev is not None and float(np.abs(small - prev).mean()) < 10:
                    print(f"LEFT-CLAMP after {k + 1} rewinds", flush=True); break
                prev = small
        stable = 0; prev_seen = None
        png, raw, fut = submit(0)
        for i in range(pans):
            nxt = None
            if i + 1 < pans:
                forward(); nxt = submit(i + 1)
            result, _ = fut.result()
            im = raw
            rows = []
            for box, text, score in result or []:
                rows.append({"text": text, "score": round(float(score), 3),
                             "box": [[round(float(v), 1) for v in p] for p in box]})
                code = norm(text).strip()
                if not pat.fullmatch(code):
                    continue
                if round(min(p[0] for p in box)) < 25:
                    continue
                m = measure_map(im, box)
                old = obs.get(code)
                if old is None or m["blue_ratio"] > old["blue_ratio"]:
                    obs[code] = {"code": code, "page": i, "ocr_score": round(float(score), 3), **m}
            pages.append({"page": i, "file": png.name, "rows": rows})
            seen = sorted({norm(r["text"]) for r in rows if pat.fullmatch(norm(r["text"]))})
            print(f"PAN {i:02d} {seen}", flush=True)
            (out / "observations.json").write_text(json.dumps(
                {"version": 2, "observations": obs, "pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")
            if prev_seen == seen and seen:
                stable += 1
            else:
                stable = 0
            prev_seen = seen
            if stable >= 2:
                print("STOP stable", flush=True); break
            if nxt is not None:
                png, raw, fut = nxt
        pool.shutdown()
        self.last_rows = pages[-1]["rows"] if pages else []
        print(f"SAVED {out} unique {len(obs)} elapsed {time.time() - self.t0:.1f}s", flush=True)
        return obs

    # ---------- panels ----------
    def check_panels(self, tag: str, pattern: str, exclude: set | None = None, pre_rows=None) -> dict:
        pat = re.compile(pattern); exclude = exclude or set()
        out = MAPS / f"panels_{tag}.json"
        old = {}
        if out.exists():
            try:
                old = json.loads(out.read_text(encoding="utf-8")).get("results", {})
            except Exception:
                old = {}
        def locate(res):
            f = {}
            for box, text, score in res:
                c = norm(text).strip()
                if pat.fullmatch(c) and c not in exclude and c not in f:
                    f[c] = (round(sum(p[0] for p in box) / 4), round(sum(p[1] for p in box) / 4))
            return f

        def locate_rows(rows):
            f = {}
            for r in rows:
                c = norm(r["text"]).strip()
                if pat.fullmatch(c) and c not in exclude and c not in f:
                    box = r["box"]
                    f[c] = (round(sum(p[0] for p in box) / 4), round(sum(p[1] for p in box) / 4))
            return f

        if pre_rows is not None:
            found = locate_rows(pre_rows)      # reuse the scan's last-page OCR, no extra OCR
        else:
            raw = self.grab()
            _, res = self.ocr_raw(raw)
            found = locate(res)
        print("visible:", list(found), flush=True)
        codes = list(found)
        for idx, code in enumerate(codes):
            if code not in found:
                print("SKIP", code); continue
            cx, cy = found[code]
            before = self.grab()
            tap(cx, cy); self.wait_change(before, timeout=1.5, settle=0.05); self.wait_still()
            png = SHOTS / f"event_{tag}_{code.replace('-', '_')}_panel.png"
            im = self.grab(); save_png(im, png)
            cyan, white = panel_measure(png)
            kind = classify(cyan, white)
            print(f"PANEL {code} cyan={cyan} white={white} -> {kind}", flush=True)
            old[code] = {"cyan": cyan, "white": white, "class": kind, "shot": png.name}
            back(); self.wait_change(im, timeout=1.5, settle=0.15)
            if idx + 1 < len(codes):
                _, res2 = self.ocr_raw(self.grab())
                found = locate(res2)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"pattern": pattern, "results": old}, ensure_ascii=False, indent=2), encoding="utf-8")
        print("saved", out, "elapsed", round(time.time() - self.t0, 1), "s", flush=True)
        return old

    # ---------- flow ----------
    def flow(self, title, pattern, tag, tabs, pans=16, xy=None):
        pos = None
        if xy:
            pos = (int(xy.split(",")[0]), int(xy.split(",")[1]))
            im = self.grab(); save_png(im, SHOTS / f"autoscan_{tag}_0_list.png")
        else:
            im, res = self.screen(f"autoscan_{tag}_0_list.png")
            pos = self.find(res, title)
        if pos is None:
            print("TITLE NOT FOUND on current screen:", title); return 2
        tap(*pos); self.wait_change(im); self.wait_still()
        im, res = self.screen(f"autoscan_{tag}_1_detail.png")
        t = self.texts(res)
        if any("查阅剧情" in x for x in t):
            print("STORY-ONLY (只有查阅剧情) -> back"); back(); time.sleep(0.8); return 0
        enter = self.find(res, "进入活动")
        if enter is None:
            print("no 进入活动 on detail page"); return 3
        tap(*enter); self.wait_change(im, timeout=2.5, settle=0.05); self.wait_still()
        im, res = self.screen(f"autoscan_{tag}_2_map.png")
        print("map screen:", " | ".join(self.texts(res)[:12])[:200], flush=True)

        map_scan_tags = []
        # main tab
        self.scan_map(tag + "-tab1", pattern, pans=pans)
        self.check_panels(tag, pattern, pre_rows=self.last_rows)
        map_scan_tags.append(tag + "-tab1")

        for i, spec in enumerate(tabs, start=2):
            if spec.startswith("xy:"):
                x, y = map(int, spec[3:].split(","))
            elif spec.startswith("text:"):
                _, res = self.screen()
                pos = self.find(res, spec[5:])
                if pos is None:
                    print("tab text not found:", spec); continue
                x, y = pos
            else:
                print("bad tab spec", spec); continue
            before = self.grab()
            tap(x, y); time.sleep(0.8)   # a locked tab shows a toast that fades — compare after it settles
            after = self.grab()
            if frames_same(before, after):
                print("TAB", i, "screen unchanged -> locked (skip)", flush=True); continue
            save_png(after, SHOTS / f"autoscan_{tag}_tab{i}.png")
            _, res = self.ocr_raw(after)
            tt = self.texts(res)
            if any("尚未解锁" in x for x in tt):
                print("TAB", i, "尚未解锁"); continue
            print("tab", i, "opened", " | ".join(tt[:8])[:150], flush=True)
            self.scan_map(tag + f"-tab{i}", pattern, pans=pans)
            self.check_panels(tag, pattern, pre_rows=self.last_rows)
            map_scan_tags.append(tag + f"-tab{i}")

        b = self.grab(); tap(80, 65); self.wait_change(b)
        b = self.grab(); tap(80, 65); self.wait_change(b)
        print("FLOW DONE", tag, "elapsed", round(time.time() - self.t0, 1), "s", flush=True)
        return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("scan-map"); a.add_argument("--tag", required=True); a.add_argument("--pattern", required=True)
    a.add_argument("--pans", type=int, default=16); a.add_argument("--settle", type=float, default=0.35)
    a.add_argument("--no-to-left", action="store_true")

    b = sub.add_parser("panels"); b.add_argument("--tag", required=True); b.add_argument("--pattern", required=True)

    c = sub.add_parser("flow"); c.add_argument("--title", required=True); c.add_argument("--pattern", required=True)
    c.add_argument("--tag", required=True); c.add_argument("--tabs", nargs="*", default=[])
    c.add_argument("--pans", type=int, default=16)
    c.add_argument("--xy", default=None, help="tap this card coord instead of finding the title (stylized titles OCR may miss)")

    a2 = sub.add_parser("probe");

    args = ap.parse_args()
    s = Scanner()
    if args.cmd == "scan-map":
        s.scan_map(args.tag, args.pattern, pans=args.pans, settle=args.settle, to_left=not args.no_to_left)
    elif args.cmd == "panels":
        s.check_panels(args.tag, args.pattern)
    elif args.cmd == "flow":
        sys.exit(s.flow(args.title, args.pattern, args.tag, args.tabs, pans=args.pans, xy=args.xy))
    elif args.cmd == "probe":
        _, res = s.screen("autoscan_probe.png")
        for box, text, score in res:
            print(round(sum(p[0] for p in box) / 4), round(sum(p[1] for p in box) / 4), round(float(score), 2), text)


if __name__ == "__main__":
    main()
