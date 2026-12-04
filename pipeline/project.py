"""Sky coordinate math: equirectangular pixels <-> (RA, Dec), and gnomonic
(tangent-plane) projection used to lay flat Hubble images onto the sphere.

Star-map convention (NASA SVS Deep Star Maps):
    * equirectangular, W x H with W == 2H
    * RA 0h is at the horizontal CENTRE of the map, RA increases to the LEFT
      (the sky as seen from the inside of the celestial sphere)
    * Dec +90 at the top row, -90 at the bottom row
So the left/right seam of the map is at RA 180 deg, not RA 0.

Pixel coordinates refer to pixel centres: pixel (x, y) covers
[x, x+1) x [y, y+1) and its centre is at (x + 0.5, y + 0.5).

Everything is vectorised with NumPy; angles are in degrees unless noted.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Equirectangular <-> sky
# ---------------------------------------------------------------------------
def pixel_to_radec(x, y, width: int, height: int):
    """Pixel (centre-based indices) -> (RA in [0, 360), Dec in [-90, 90])."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    ra = np.mod((0.5 - (x + 0.5) / width) * 360.0, 360.0)
    dec = 90.0 - (y + 0.5) / height * 180.0
    return ra, dec


def radec_to_pixel(ra, dec, width: int, height: int):
    """(RA, Dec) -> fractional pixel coordinates, x in [-0.5, W-0.5)."""
    ra = np.asarray(ra, dtype=np.float64)
    dec = np.asarray(dec, dtype=np.float64)
    u = np.mod(0.5 - ra / 360.0, 1.0)
    x = u * width - 0.5
    y = (90.0 - dec) / 180.0 * height - 0.5
    return x, y


# ---------------------------------------------------------------------------
# Gnomonic projection
# ---------------------------------------------------------------------------
def gnomonic_forward(ra, dec, ra0: float, dec0: float):
    """Project sky points onto the plane tangent at (ra0, dec0).

    Returns (xi, eta, cos_c): xi points East (towards increasing RA), eta
    points North, both in tangent-plane units (tan of angular distance).
    cos_c <= 0 means the point is on the far hemisphere and is invalid.
    """
    ra = np.radians(ra)
    dec = np.radians(dec)
    a0, d0 = np.radians(ra0), np.radians(dec0)
    dra = ra - a0
    cos_c = np.sin(d0) * np.sin(dec) + np.cos(d0) * np.cos(dec) * np.cos(dra)
    safe = np.where(cos_c > 1e-9, cos_c, 1e-9)
    xi = np.cos(dec) * np.sin(dra) / safe
    eta = (np.cos(d0) * np.sin(dec) - np.sin(d0) * np.cos(dec) * np.cos(dra)) / safe
    return xi, eta, cos_c


def gnomonic_inverse(xi, eta, ra0: float, dec0: float):
    """Inverse of :func:`gnomonic_forward`: tangent plane -> (RA, Dec)."""
    xi = np.asarray(xi, dtype=np.float64)
    eta = np.asarray(eta, dtype=np.float64)
    a0, d0 = np.radians(ra0), np.radians(dec0)
    rho = np.hypot(xi, eta)
    c = np.arctan(rho)
    sin_c, cos_c = np.sin(c), np.cos(c)
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.where(rho > 0, eta * sin_c / np.where(rho > 0, rho, 1), 0.0)
    dec = np.arcsin(cos_c * np.sin(d0) + ratio * np.cos(d0))
    ra = a0 + np.arctan2(xi * sin_c, rho * np.cos(d0) * cos_c - eta * np.sin(d0) * sin_c)
    return np.mod(np.degrees(ra), 360.0), np.degrees(dec)


# ---------------------------------------------------------------------------
# Tangent plane <-> image pixels
# ---------------------------------------------------------------------------
@dataclass
class Placement:
    """Where and how big a flat image sits on the sky."""

    ra: float               # centre RA (deg)
    dec: float              # centre Dec (deg)
    size_deg: float         # angular size of the image's LONGER side
    img_w: int
    img_h: int
    rotation_deg: float = 0.0

    @property
    def px_per_unit(self) -> float:
        """Image pixels per tangent-plane unit."""
        half = np.tan(np.radians(self.size_deg) / 2.0)
        return (max(self.img_w, self.img_h) / 2.0) / half

    @property
    def angular_radius_deg(self) -> float:
        """Angular distance from the centre to the farthest image corner."""
        s = self.px_per_unit
        corner = np.hypot(self.img_w / 2.0, self.img_h / 2.0) / s
        return float(np.degrees(np.arctan(corner)))


def tangent_to_image(xi, eta, p: Placement):
    """Tangent plane -> fractional image pixel coordinates.

    Astronomical images are displayed North-up, East-left, so increasing xi
    (East) moves LEFT in the image and increasing eta (North) moves UP.
    """
    th = np.radians(p.rotation_deg)
    c, s = np.cos(th), np.sin(th)
    # Undo the on-sky rotation (counter-clockwise as seen on screen).
    xr = c * xi - s * eta
    yr = s * xi + c * eta
    k = p.px_per_unit
    u = (p.img_w - 1) / 2.0 - xr * k
    v = (p.img_h - 1) / 2.0 - yr * k
    return u, v


def image_to_tangent(u, v, p: Placement):
    """Inverse of :func:`tangent_to_image`."""
    k = p.px_per_unit
    xr = ((p.img_w - 1) / 2.0 - np.asarray(u, dtype=np.float64)) / k
    yr = ((p.img_h - 1) / 2.0 - np.asarray(v, dtype=np.float64)) / k
    th = np.radians(p.rotation_deg)
    c, s = np.cos(th), np.sin(th)
    xi = c * xr + s * yr
    eta = -s * xr + c * yr
    return xi, eta


# ---------------------------------------------------------------------------
# Patch footprint on the equirectangular map
# ---------------------------------------------------------------------------
def patch_bounds(p: Placement, width: int, height: int, margin_deg: float = 0.5):
    """Rows and (wrapped) columns of the output map the patch may touch.

    Returns (rows, cols): ``rows`` is a contiguous int array; ``cols`` is an int
    array taken modulo ``width``, so a patch that straddles the RA 180 seam gets
    columns from both the right and left edges of the map.
    """
    r = p.angular_radius_deg + margin_deg
    dec_lo = max(-90.0, p.dec - r)
    dec_hi = min(90.0, p.dec + r)

    _, y_top = radec_to_pixel(0.0, dec_hi, width, height)
    _, y_bot = radec_to_pixel(0.0, dec_lo, width, height)
    rows = np.arange(max(0, int(np.floor(y_top))), min(height, int(np.ceil(y_bot)) + 1))

    max_abs_dec = max(abs(dec_lo), abs(dec_hi))
    if dec_hi >= 90.0 or dec_lo <= -90.0 or max_abs_dec >= 89.0:
        half_ra = 180.0
    else:
        # Half-width in RA of a small circle of radius r around (ra, dec).
        s = np.sin(np.radians(r)) / np.cos(np.radians(p.dec))
        half_ra = 180.0 if s >= 1.0 else float(np.degrees(np.arcsin(s))) + margin_deg
        half_ra = min(half_ra, 180.0)

    if half_ra >= 180.0:
        cols = np.arange(width)
    else:
        # RA increases to the left, so the left edge is at ra + half_ra.
        x_left, _ = radec_to_pixel(p.ra + half_ra, 0.0, width, height)
        n = int(np.ceil(2.0 * half_ra / 360.0 * width)) + 2
        start = int(np.floor(x_left))
        cols = np.mod(np.arange(start, start + n), width)
    return rows, cols


def build_sample_maps(p: Placement, rows: np.ndarray, cols: np.ndarray, width: int, height: int):
    """For every output pixel in rows x cols, the image coordinate to sample.

    Returns float32 (map_u, map_v) of shape (len(rows), len(cols)); pixels on
    the far hemisphere get -1 (sampled as transparent).
    """
    xx, yy = np.meshgrid(cols.astype(np.float64), rows.astype(np.float64))
    ra, dec = pixel_to_radec(xx, yy, width, height)
    xi, eta, cos_c = gnomonic_forward(ra, dec, p.ra, p.dec)
    u, v = tangent_to_image(xi, eta, p)
    invalid = cos_c <= 1e-6
    u[invalid] = -1e4
    v[invalid] = -1e4
    return u.astype(np.float32), v.astype(np.float32)


def reproject(image: np.ndarray, alpha: np.ndarray, p: Placement, width: int, height: int):
    """Gnomonically reproject an RGB image + alpha onto the equirectangular grid.

    Returns (rows, cols, rgb_patch, alpha_patch) where the patches are float32
    arrays sized (len(rows), len(cols)) ready to be blended at
    ``sky[np.ix_(rows, cols)]``.
    """
    rows, cols = patch_bounds(p, width, height)
    map_u, map_v = build_sample_maps(p, rows, cols, width, height)
    rgb = cv2.remap(image, map_u, map_v, interpolation=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    a = cv2.remap(alpha, map_u, map_v, interpolation=cv2.INTER_LINEAR,
                  borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return rows, cols, rgb, a


def outline_radec(p: Placement, samples_per_side: int = 64):
    """Sky coordinates of the image border (for preview outlines)."""
    w, h = p.img_w - 1, p.img_h - 1
    t = np.linspace(0.0, 1.0, samples_per_side, endpoint=False)
    u = np.concatenate([t * w, np.full_like(t, w), (1 - t) * w, np.zeros_like(t)])
    v = np.concatenate([np.zeros_like(t), t * h, np.full_like(t, h), (1 - t) * h])
    xi, eta = image_to_tangent(u, v, p)
    return gnomonic_inverse(xi, eta, p.ra, p.dec)
