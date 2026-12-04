"""Small annotated preview: RA/Dec grid plus an outline and label per patch."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .project import Placement, outline_radec, radec_to_pixel

GRID_COLOR = (70, 70, 90)      # BGR
OUTLINE_COLOR = (80, 220, 255)
TEXT_COLOR = (255, 255, 255)


def _polyline_segments(x: np.ndarray, y: np.ndarray, width: int):
    """Split a closed outline wherever it jumps across the left/right seam."""
    pts = np.stack([x, y], axis=1)
    pts = np.vstack([pts, pts[:1]])
    jumps = np.flatnonzero(np.abs(np.diff(pts[:, 0])) > width / 2) + 1
    return np.split(pts, jumps)


def draw_grid(img: np.ndarray):
    h, w = img.shape[:2]
    for ra in range(0, 360, 30):
        x, _ = radec_to_pixel(ra, 0, w, h)
        xi = int(round(float(x)))
        cv2.line(img, (xi, 0), (xi, h - 1), GRID_COLOR, 1)
        cv2.putText(img, f"{ra // 15}h", (xi + 3, h // 2 - 4), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4, GRID_COLOR, 1, cv2.LINE_AA)
    for dec in range(-60, 61, 30):
        _, y = radec_to_pixel(0, dec, w, h)
        yi = int(round(float(y)))
        cv2.line(img, (0, yi), (w - 1, yi), GRID_COLOR, 1)
        cv2.putText(img, f"{dec:+d}", (3, yi - 3), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4, GRID_COLOR, 1, cv2.LINE_AA)


def save_preview(sky_rgb: np.ndarray, placed: list[tuple[str, Placement]], path: Path, width: int = 2048):
    h = width // 2
    small = cv2.resize(sky_rgb, (width, h), interpolation=cv2.INTER_AREA)
    img = cv2.cvtColor((np.clip(small, 0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
    draw_grid(img)
    for label, p in placed:
        ra, dec = outline_radec(p)
        x, y = radec_to_pixel(ra, dec, width, h)
        for seg in _polyline_segments(x, y, width):
            if len(seg) > 1:
                cv2.polylines(img, [np.round(seg).astype(np.int32)], False, OUTLINE_COLOR, 1, cv2.LINE_AA)
        cx, cy = radec_to_pixel(p.ra, p.dec, width, h)
        cx, cy = int(round(float(cx))), int(round(float(cy)))
        cv2.drawMarker(img, (cx, cy), OUTLINE_COLOR, cv2.MARKER_CROSS, 8, 1)
        ty = int(np.max(y)) + 14 if cy < h - 40 else int(np.min(y)) - 6
        cv2.putText(img, label, (cx - 4 * len(label), ty), cv2.FONT_HERSHEY_SIMPLEX,
                    0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, label, (cx - 4 * len(label), ty), cv2.FONT_HERSHEY_SIMPLEX,
                    0.45, TEXT_COLOR, 1, cv2.LINE_AA)
    cv2.imwrite(str(path), img)
