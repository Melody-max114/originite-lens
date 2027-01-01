"""Shared fast RapidOCR factory for the scanner scripts.

Tuning measured on this machine (2560x1440 screenshots):
  default RapidOCR():                2.75-2.86 s / screen
  use_angle_cls=False:               2.14 s
  + det limit_side_len 480:          1.2 s   (same 22 texts, same stage codes)
  limit 360:                         1.13 s  (no further gain)
All scanner text is upright, so the angle classifier is unnecessary.
"""
from rapidocr_onnxruntime import RapidOCR

DET_LIMIT = 480


def make_ocr(limit: int = DET_LIMIT) -> RapidOCR:
    ocr = RapidOCR(use_angle_cls=False)
    try:
        ocr.text_detector.preprocess_op[0].limit_side_len = limit
    except Exception:
        pass
    return ocr
