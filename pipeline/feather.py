"""Prepare a Hubble image for blending: crop borders, build a soft alpha mask.

The alpha mask is the product of
  * a feather mask: 1 in the interior, smoothly falling to 0 at the edges,
    with an optional low-frequency wobble so the edge is organic rather
    than a visible rectangle;
  * an optional background mask: the image's own dark sky becomes
    transparent, so it doesn't paint a dark rectangle over the star map.
"""
from __future__ import annotations

import cv2
import numpy as np


def luminance(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def crop_borders(rgb: np.ndarray, threshold: float = 0.02, min_fraction: float = 0.02) -> np.ndarray:
    """Trim black (or near-black) border rows/columns.

    A row/column counts as border when fewer than ``min_fraction`` of its
    pixels are brighter than ``threshold``. Only the outer runs are removed,
    so a dark band in the middle of the image is never cut out.
    """
    bright = luminance(rgb) > threshold
    rows = np.flatnonzero(bright.mean(axis=1) >= min_fraction)
    cols = np.flatnonzero(bright.mean(axis=0) >= min_fraction)
    if rows.size == 0 or cols.size == 0:
        return rgb
    return rgb[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def _low_frequency_noise(h: int, w: int, cells: int, rng: np.random.Generator) -> np.ndarray:
    """Smooth noise in [-1, 1]: a coarse random grid upsampled with bicubic."""
    cells = max(2, int(cells))
    gh = max(2, int(round(cells * h / max(h, w))) + 1)
    gw = max(2, int(round(cells * w / max(h, w))) + 1)
    grid = rng.uniform(-1.0, 1.0, size=(gh, gw)).astype(np.float32)
    noise = cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(noise, -1.0, 1.0)


def feather_mask(h: int, w: int, feather: float = 0.25, edge_noise: float = 0.35,
                 noise_cells: int = 6, seed: int = 0) -> np.ndarray:
    """Alpha in [0, 1] that fades to 0 at the image edges.

    ``feather`` is the fade width as a fraction of the shorter side. The fade
    follows the distance to the nearest edge (distance transform), so corners
    are rounded; ``edge_noise`` shifts that distance by low-frequency noise
    (as a fraction of the feather width) to break up the straight edges.
    """
    inside = np.zeros((h + 2, w + 2), np.uint8)
    inside[1:-1, 1:-1] = 1
    dist = cv2.distanceTransform(inside, cv2.DIST_L2, 5)[1:-1, 1:-1]
    fw = max(1.0, feather * min(h, w))
    if edge_noise > 0:
        rng = np.random.default_rng(seed)
        dist = dist + edge_noise * fw * _low_frequency_noise(h, w, noise_cells, rng)
    # Reserve the outermost ~noise band so the edge always reaches exactly 0.
    lo = edge_noise * fw
    return smoothstep(lo, lo + fw, dist).astype(np.float32)


def background_mask(rgb: np.ndarray, low: float = 0.03, high: float = 0.18) -> np.ndarray:
    """Alpha from (blurred) luminance: dark sky -> 0, nebula/galaxy -> 1."""
    lum = luminance(rgb).astype(np.float32)
    k = max(3, (min(rgb.shape[:2]) // 100) | 1)  # odd kernel, ~1% of the image
    lum = cv2.GaussianBlur(lum, (k, k), 0)
    return smoothstep(low, high, lum).astype(np.float32)


def prepare_image(rgb: np.ndarray, opts: dict, seed: int = 0, max_side: int | None = None):
    """Crop, optionally shrink, then build the combined alpha.

    ``max_side`` pre-shrinks the image (area filter) so that bilinear sampling
    during reprojection doesn't alias: a 6000 px Hubble frame squeezed into a
    ~160 px patch would otherwise shimmer and sparkle.
    Returns (rgb, alpha) as float32.
    """
    rgb = crop_borders(rgb, threshold=opts.get("border_threshold", 0.02))
    h, w = rgb.shape[:2]
    if max_side and max(h, w) > max_side:
        f = max_side / max(h, w)
        rgb = cv2.resize(rgb, (max(2, round(w * f)), max(2, round(h * f))),
                         interpolation=cv2.INTER_AREA)
        h, w = rgb.shape[:2]
    alpha = feather_mask(h, w, feather=opts.get("feather", 0.25),
                         edge_noise=opts.get("edge_noise", 0.35),
                         noise_cells=opts.get("edge_noise_scale", 6), seed=seed)
    if opts.get("suppress_background", True):
        alpha *= background_mask(rgb, opts.get("background_low", 0.03),
                                 opts.get("background_high", 0.18))
    return rgb.astype(np.float32), alpha
