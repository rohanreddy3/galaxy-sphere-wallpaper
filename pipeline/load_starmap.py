"""Load the NASA SVS Deep Star Map and tone-map it to display-referred RGB.

The SVS maps ship as OpenEXR half-float, linear HDR. We read them with the
official ``OpenEXR`` Python bindings (pip wheels exist for Windows), falling
back to OpenCV's EXR reader. Plain JPG/PNG equirectangular maps are accepted
too and are assumed to already be sRGB.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

DOWNLOAD_HELP = """
No star map found. Tried:
{tried}

Download the base sky map (4K) from NASA's Scientific Visualization Studio:
  1. Open https://svs.gsfc.nasa.gov/4851  (Deep Star Maps 2020)
  2. Under the download list, pick the celestial-coordinates map
     "starmap_2020_4k.exr" (4096 x 2048, OpenEXR).
  3. Save it as:  assets/starmap/starmap_2020_4k.exr

(A plain equirectangular JPG/PNG, e.g. assets/starmap/starmap.jpg, also works.)
"""


class StarmapMissing(FileNotFoundError):
    pass


def find_starmap(candidates: list[str], root: Path) -> Path:
    tried = []
    for c in candidates:
        p = (root / c).resolve()
        tried.append(str(p))
        if p.is_file():
            return p
    raise StarmapMissing(DOWNLOAD_HELP.format(tried="\n".join(f"  - {t}" for t in tried)))


# ---------------------------------------------------------------------------
# EXR reading
# ---------------------------------------------------------------------------
def _read_exr_openexr(path: Path) -> np.ndarray:
    import OpenEXR  # type: ignore

    with OpenEXR.File(str(path)) as f:
        channels = f.channels()
        if "RGB" in channels:
            rgb = np.asarray(channels["RGB"].pixels)
        elif "RGBA" in channels:
            rgb = np.asarray(channels["RGBA"].pixels)[..., :3]
        elif all(k in channels for k in ("R", "G", "B")):
            rgb = np.stack([np.asarray(channels[k].pixels) for k in ("R", "G", "B")], axis=-1)
        elif "Y" in channels:  # luminance-only file
            y = np.asarray(channels["Y"].pixels)
            rgb = np.stack([y, y, y], axis=-1)
        else:
            raise ValueError(f"Unsupported EXR channel layout: {list(channels)}")
    return rgb.astype(np.float32)


def _read_exr_opencv(path: Path) -> np.ndarray:
    os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
    import cv2

    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED | cv2.IMREAD_ANYDEPTH | cv2.IMREAD_ANYCOLOR)
    if img is None:
        raise IOError(f"OpenCV could not read {path} (EXR support may be disabled in this build)")
    if img.ndim == 2:
        img = np.stack([img] * 3, axis=-1)
    return img[..., 2::-1].astype(np.float32)  # BGR(A) -> RGB


def read_exr(path: Path) -> np.ndarray:
    errors = []
    for reader in (_read_exr_openexr, _read_exr_opencv):
        try:
            return reader(path)
        except Exception as exc:  # noqa: BLE001 - try the next backend
            errors.append(f"{reader.__name__}: {exc}")
    raise IOError("Could not read EXR:\n  " + "\n  ".join(errors))


# ---------------------------------------------------------------------------
# Tone mapping
# ---------------------------------------------------------------------------
def srgb_encode(x: np.ndarray) -> np.ndarray:
    """Exact sRGB transfer curve (linear 0..1 -> encoded 0..1)."""
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_decode(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


def tonemap(hdr: np.ndarray, exposure=1.0, black_point=0.0, curve="reinhard",
            reinhard_white=4.0, gamma=2.2) -> np.ndarray:
    """Linear HDR -> display-encoded float RGB in [0, 1].

    Extended Reinhard compresses bright stars smoothly instead of clipping
    them, while keeping the faint background near (not crushed to) black.
    Reinhard is applied to luminance and the RGB ratios are preserved, so
    star colours do not wash out to white.
    """
    x = np.maximum(hdr * float(exposure) - float(black_point), 0.0)
    if curve == "reinhard":
        lum = 0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2]
        lw2 = float(reinhard_white) ** 2
        lum_t = lum * (1.0 + lum / lw2) / (1.0 + lum)
        scale = np.where(lum > 1e-12, lum_t / np.maximum(lum, 1e-12), 0.0)
        x = x * scale[..., None]
    elif curve != "clip":
        raise ValueError(f"Unknown tonemap curve: {curve!r}")
    x = np.clip(x, 0.0, 1.0)
    if gamma and gamma > 0:
        return np.power(x, 1.0 / float(gamma)).astype(np.float32)
    return srgb_encode(x).astype(np.float32)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def load_starmap(path: Path, tonemap_cfg: dict, out_width: int) -> np.ndarray:
    """Return the sky as float32 RGB in [0, 1], resized to out_width x out_width/2."""
    import cv2

    if path.suffix.lower() == ".exr":
        hdr = read_exr(path)
        rgb = tonemap(hdr, **tonemap_cfg)
    else:
        bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if bgr is None:
            raise IOError(f"Could not read image {path}")
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0

    h, w = rgb.shape[:2]
    if abs(w - 2 * h) > 1:
        print(f"  ! warning: star map is {w}x{h}, not 2:1 - it will be stretched")
    out_h = out_width // 2
    if (w, h) != (out_width, out_h):
        interp = cv2.INTER_AREA if w > out_width else cv2.INTER_CUBIC
        rgb = cv2.resize(rgb, (out_width, out_h), interpolation=interp)
    return np.clip(rgb, 0.0, 1.0).astype(np.float32)
