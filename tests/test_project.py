"""Tests for the sky coordinate math and reprojection."""
import numpy as np
import pytest

from pipeline.feather import feather_mask
from pipeline.project import (Placement, gnomonic_forward, gnomonic_inverse, image_to_tangent,
                              patch_bounds, pixel_to_radec, radec_to_pixel, reproject,
                              tangent_to_image)

W, H = 4096, 2048


def test_radec_pixel_round_trip():
    rng = np.random.default_rng(1)
    ra = rng.uniform(0, 360, 1000)
    dec = rng.uniform(-89.9, 89.9, 1000)
    x, y = radec_to_pixel(ra, dec, W, H)
    ra2, dec2 = pixel_to_radec(x, y, W, H)
    dra = (ra2 - ra + 180) % 360 - 180
    assert np.max(np.abs(dra)) < 1e-9
    assert np.max(np.abs(dec2 - dec)) < 1e-9


def test_starmap_convention():
    """RA 0 at the map centre, RA increasing to the left, Dec +90 at the top."""
    x0, y0 = radec_to_pixel(0.0, 0.0, W, H)
    assert x0 == pytest.approx(W / 2 - 0.5)
    assert y0 == pytest.approx(H / 2 - 0.5)
    x90, _ = radec_to_pixel(90.0, 0.0, W, H)
    assert x90 < x0                                   # RA increases to the left
    _, ytop = radec_to_pixel(0.0, 90.0, W, H)
    assert ytop == pytest.approx(-0.5)


def test_gnomonic_round_trip():
    rng = np.random.default_rng(2)
    ra0, dec0 = 161.27, -59.87
    ra = ra0 + rng.uniform(-15, 15, 500)
    dec = dec0 + rng.uniform(-10, 10, 500)
    xi, eta, cos_c = gnomonic_forward(ra, dec, ra0, dec0)
    assert np.all(cos_c > 0)
    ra2, dec2 = gnomonic_inverse(xi, eta, ra0, dec0)
    assert np.max(np.abs((ra2 - ra + 180) % 360 - 180)) < 1e-8
    assert np.max(np.abs(dec2 - dec)) < 1e-8


@pytest.mark.parametrize("rot", [0.0, 33.0])
def test_gnomonic_center_maps_to_image_center(rot):
    p = Placement(ra=274.70, dec=-13.81, size_deg=14, img_w=801, img_h=601, rotation_deg=rot)
    xi, eta, _ = gnomonic_forward(p.ra, p.dec, p.ra, p.dec)
    u, v = tangent_to_image(xi, eta, p)
    assert u == pytest.approx((p.img_w - 1) / 2)
    assert v == pytest.approx((p.img_h - 1) / 2)
    # and the image <-> tangent mapping is self-consistent
    xi2, eta2 = image_to_tangent(123.0, 456.0, p)
    u2, v2 = tangent_to_image(xi2, eta2, p)
    assert (u2, v2) == pytest.approx((123.0, 456.0))


def test_image_orientation_north_up_east_left():
    p = Placement(ra=100.0, dec=10.0, size_deg=10, img_w=101, img_h=101)
    # A point slightly North appears above the centre (smaller v) ...
    xi, eta, _ = gnomonic_forward(100.0, 11.0, p.ra, p.dec)
    _, v = tangent_to_image(xi, eta, p)
    assert v < 50
    # ... and a point slightly East (larger RA) appears to the left (smaller u).
    xi, eta, _ = gnomonic_forward(101.0, 10.0, p.ra, p.dec)
    u, _ = tangent_to_image(xi, eta, p)
    assert u < 50


def test_display_size_matches_angular_size():
    p = Placement(ra=0.0, dec=0.0, size_deg=12, img_w=1000, img_h=500)
    u_left, _ = tangent_to_image(*image_to_tangent(0, 249.5, p), p)
    xi_l, _ = image_to_tangent(-0.5, 249.5, p)
    xi_r, _ = image_to_tangent(999.5, 249.5, p)
    width_deg = np.degrees(np.arctan(xi_l) - np.arctan(xi_r))
    assert width_deg == pytest.approx(12.0, rel=1e-3)
    assert u_left == pytest.approx(0.0)


def _place(ra, dec, size=12):
    img = np.ones((200, 300, 3), np.float32)
    alpha = feather_mask(200, 300, feather=0.25, edge_noise=0.0)
    p = Placement(ra=ra, dec=dec, size_deg=size, img_w=300, img_h=200)
    rows, cols, rgb, a = reproject(img, alpha, p, W, H)
    canvas = np.zeros((H, W), np.float32)
    canvas[np.ix_(rows, cols)] = a
    return canvas, p


def test_patch_at_ra0_lands_in_the_middle():
    canvas, _ = _place(0.0, 0.0)
    ys, xs = np.nonzero(canvas > 0.5)
    assert abs(xs.mean() - (W / 2 - 0.5)) < 2
    assert abs(ys.mean() - (H / 2 - 0.5)) < 2


def test_patch_on_the_seam_is_split_across_left_and_right_edges():
    """The map's left/right seam is RA 180 (RA 0 is the centre)."""
    canvas, p = _place(180.0, 5.0)
    rows, cols = patch_bounds(p, W, H)
    assert 0 in cols and (W - 1) in cols and len(cols) < W
    left = canvas[:, :50].sum()
    right = canvas[:, -50:].sum()
    assert left > 0 and right > 0
    assert left == pytest.approx(right, rel=0.05)   # symmetric about the seam
    # Continuity: the alpha just left of the seam equals the alpha just right of it.
    row = int(round(radec_to_pixel(0, 5.0, W, H)[1]))
    assert canvas[row, 0] == pytest.approx(canvas[row, W - 1], abs=0.02)
    assert canvas[row, 0] > 0.9


def test_patch_crossing_ra0_has_no_gap():
    canvas, _ = _place(359.0, 0.0)          # straddles RA 0/360 at the map centre
    row = H // 2
    line = canvas[row, W // 2 - 20: W // 2 + 20]
    assert np.all(line > 0.9)


def test_high_dec_patch_is_wider_in_x():
    """Gnomonic reprojection stretches a patch horizontally by ~1/cos(dec)."""
    c0, _ = _place(30.0, 0.0)
    c60, _ = _place(30.0, -60.0)

    def width_at_center(canvas):
        ys, xs = np.nonzero(canvas > 0.5)
        mid = int(np.median(ys))
        row = xs[ys == mid]
        return row.max() - row.min()

    ratio = width_at_center(c60) / width_at_center(c0)
    assert ratio == pytest.approx(2.0, rel=0.1)


def test_patch_near_pole_does_not_crash():
    canvas, _ = _place(10.0, 85.0, size=14)
    assert canvas.max() > 0.9


def test_rotation_matches_esa_north_convention():
    """ESA 'North is X deg right of vertical' == rotation_deg = +X.

    With rotation_deg = +X the image's 'up' axis must point X deg from North
    towards East on the sky (so North appears X deg clockwise from image-up).
    """
    p = Placement(ra=50.0, dec=10.0, size_deg=10, img_w=101, img_h=101, rotation_deg=30.0)
    xi, eta = image_to_tangent(50.0, 0.0, p)          # a point straight "up" in the image
    assert np.degrees(np.arctan2(xi, eta)) == pytest.approx(30.0)
