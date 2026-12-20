"""
app/utils/image_preprocess.py
Clean-up applied to scanned pages and photos before Tesseract reads them.

  1. grayscale, upscale small images to about 300 dpi for an A4 page
  2. light denoise (median filter) and contrast stretch
  3. deskew: try angles in +/-6 degrees and keep the one whose row-ink profile is sharpest
  4. binarise with Otsu's threshold (handles grey backgrounds and uneven scans)
  5. remove long ruling lines (table borders), which otherwise merge into the text

Only Pillow and NumPy are used, so nothing extra has to be installed.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter, ImageOps

TARGET_WIDTH = 2000            # px; roughly 240-300 dpi for an A4 / Letter page
MAX_SKEW = 6.0                 # degrees searched either side
LINE_FRACTION = 0.45           # a row/column this fraction "ink" (in a long run) is a ruling line


def otsu_threshold(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = gray.size
    cum = np.cumsum(hist)
    cum_mean = np.cumsum(hist * np.arange(256))
    mean_all = cum_mean[-1] / total
    w0 = cum / total
    w1 = 1.0 - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        m0 = cum_mean / np.maximum(cum, 1)
        m1 = (cum_mean[-1] - cum_mean) / np.maximum(total - cum, 1)
        between = w0 * w1 * (m0 - m1) ** 2
    between[~np.isfinite(between)] = 0
    t = int(np.argmax(between))
    return t if 0 < t < 255 else int(mean_all)


def estimate_skew(gray: Image.Image) -> float:
    """Angle (degrees) that makes text rows most horizontal; coarse then fine search."""
    small = gray.copy()
    small.thumbnail((900, 900))
    arr = np.asarray(small)
    ink = Image.fromarray(((arr < otsu_threshold(arr)) * 255).astype(np.uint8))

    def score(angle: float) -> float:
        rot = np.asarray(ink.rotate(angle, resample=Image.Resampling.NEAREST, expand=False, fillcolor=0), dtype=np.float32)
        prof = rot.sum(axis=1)
        return float(np.sum(np.diff(prof) ** 2))          # sharp row transitions = level text

    coarse = np.arange(-MAX_SKEW, MAX_SKEW + 0.01, 1.0)
    best = max(coarse, key=score)
    fine = np.arange(best - 1.0, best + 1.01, 0.2)
    return float(max(fine, key=score))


def _remove_lines(binary: np.ndarray) -> np.ndarray:
    """binary: True = ink. Blank out long horizontal and vertical runs (table borders)."""
    out = binary.copy()
    h, w = binary.shape
    for axis, length in ((1, w), (0, h)):
        a = binary if axis == 1 else binary.T
        o = out if axis == 1 else out.T
        min_run = int(length * LINE_FRACTION) if axis == 1 else int(length * 0.08)
        # run lengths of ink along each row (or column)
        padded = np.pad(a, ((0, 0), (1, 1)), constant_values=False).astype(np.int8)
        d = np.diff(padded, axis=1)
        for r in np.where(a.sum(axis=1) >= min_run)[0]:
            starts = np.where(d[r] == 1)[0]
            ends = np.where(d[r] == -1)[0]
            for s, e in zip(starts, ends):
                if e - s >= min_run:
                    o[r, s:e] = False
    return out


def preprocess_for_ocr(img: Image.Image, remove_lines: bool = True, binarize: bool = False) -> Image.Image:
    """Deskewed, upscaled, line-free page. Stays greyscale by default: hard thresholding was
    measured to turn thin commas into dots in amounts (10,04,750 -> 10,04.750)."""
    gray = ImageOps.exif_transpose(img)
    gray = ImageOps.grayscale(gray)
    if gray.width < TARGET_WIDTH:
        s = TARGET_WIDTH / gray.width
        gray = gray.resize((TARGET_WIDTH, int(gray.height * s)), Image.Resampling.LANCZOS)
    gray = ImageOps.autocontrast(gray.filter(ImageFilter.MedianFilter(3)), cutoff=1)
    angle = estimate_skew(gray)
    if abs(angle) >= 0.2:
        gray = gray.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    arr = np.asarray(gray).copy()
    ink = arr < otsu_threshold(arr)
    if remove_lines:
        lines = ink & ~_remove_lines(ink)                  # pixels that belong to ruling lines
        # widen by 2 px so the anti-aliased edges of each line go too
        grown = lines.copy()
        for dy in (-2, -1, 1, 2):
            grown |= np.roll(lines, dy, axis=0)
            grown |= np.roll(lines, dy, axis=1)
        arr[grown] = 255
        ink &= ~grown
    if binarize:
        return Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))
    return Image.fromarray(arr)
