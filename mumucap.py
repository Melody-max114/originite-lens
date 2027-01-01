"""MuMu native screenshot + touch (same path AALC uses: external_renderer_ipc.dll).

AALC 的取图不是 adb screencap，而是 MuMu 的 `nemu_capture_display` IPC —
实测 2560x1440 一帧约 0.01s，而 adb exec-out screencap -p 约 0.9s（慢 90 倍）。
本模块把那条路抽出来：ctypes 调 DLL，直接拿 RGBA buffer → BGR ndarray。
（同样的 nemu_input_event_touch_down/up 也可以代替 adb shell input tap。）
"""
import ctypes
import time
import numpy as np
import cv2

DLL_PATHS = [
    r"E:\Games\MuMuPlayer\nx_main\sdk\external_renderer_ipc.dll",
    r"E:\Games\MuMuPlayer\nx_device\15.0\shell\sdk\external_renderer_ipc.dll",
]
MUMU_ROOT = r"E:\Games\MuMuPlayer"


class NemuCapture:
    def __init__(self):
        lib = None
        for p in DLL_PATHS:
            try:
                lib = ctypes.CDLL(p); break
            except OSError:
                continue
        if lib is None:
            raise RuntimeError("external_renderer_ipc.dll not loaded")
        self.lib = lib
        lib.nemu_connect.restype = ctypes.c_int
        self.cid = lib.nemu_connect(MUMU_ROOT, 0)
        if not self.cid:
            raise RuntimeError("nemu_connect failed")
        w = ctypes.c_int(); h = ctypes.c_int()
        ret = lib.nemu_capture_display(self.cid, 0, 0, ctypes.byref(w), ctypes.byref(h), None)
        if ret != 0 or w.value <= 0:
            raise RuntimeError("nemu_capture_display get_resolution failed")
        self.w, self.h = w.value, h.value
        self.buf = (ctypes.c_ubyte * (self.w * self.h * 4))()
        self._w = ctypes.c_int(self.w); self._h = ctypes.c_int(self.h)

    def grab(self):
        """returns BGR uint8 ndarray (same convention as cv2.imread)"""
        ret = self.lib.nemu_capture_display(
            self.cid, 0, self.w * self.h * 4, ctypes.byref(self._w), ctypes.byref(self._h), self.buf)
        if ret != 0:
            raise RuntimeError(f"nemu_capture_display ret={ret}")
        arr = np.frombuffer(self.buf, np.uint8).reshape(self.h, self.w, 4)
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        return np.ascontiguousarray(cv2.flip(bgr, 0))

    # ---- native touch (replaces `adb shell input tap`) ----
    def touch_down(self, x, y):
        return self.lib.nemu_input_event_touch_down(self.cid, 0, int(x), int(y))

    def touch_up(self):
        return self.lib.nemu_input_event_touch_up(self.cid, 0)

    def tap(self, x, y, hold=0.03):
        self.touch_down(x, y); time.sleep(hold); self.touch_up(); time.sleep(0.02)

    def swipe(self, x1, y1, x2, y2, steps=6, dt=0.03):
        """simple interpolated drag: down → several down(move) → up"""
        for i in range(steps):
            t = i / max(1, steps - 1)
            self.touch_down(round(x1 + (x2 - x1) * t), round(y1 + (y2 - y1) * t))
            time.sleep(dt)
        time.sleep(0.05); self.touch_up(); time.sleep(0.05)


def save_png(bgr, path):
    ok, buf = cv2.imencode(".png", bgr, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    if not ok:
        raise IOError("imencode failed")
    buf.tofile(str(path))


if __name__ == "__main__":
    import sys
    n = NemuCapture()
    t = time.time()
    im = n.grab()
    print("capture", im.shape, round(time.time() - t, 3), "s")
    if len(sys.argv) > 1:
        save_png(im, sys.argv[1]); print("saved", sys.argv[1])
