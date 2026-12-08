"""Build the equirectangular sky texture for the wallpaper.

    python -m pipeline.build_sky [--config config.yaml] [--inline-texture | --no-inline-texture]

Steps: load + tone-map the NASA star map -> for each Hubble image: crop,
feather, gnomonic reprojection, blend -> optional grade -> export sky.jpg,
preview.png, objects.json and sky_data.js.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

from .feather import luminance, prepare_image
from .load_starmap import StarmapMissing, find_starmap, load_starmap
from .preview import save_preview
from .project import Placement, radec_to_pixel, reproject

ROOT = Path(__file__).resolve().parent.parent

def _rel(path: Path) -> str:
    """Path relative to the project root when possible (for log output)."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


CREDIT = "Star map: NASA/Goddard SVS · Images: NASA Roman, ESA/Hubble, ESA/Webb & NASA · Composited by {author}"


# ---------------------------------------------------------------------------
# Blending and grading
# ---------------------------------------------------------------------------
def blend(base: np.ndarray, src: np.ndarray, alpha: np.ndarray, mode: str,
          opacity: float, brightness: float) -> np.ndarray:
    a = (alpha * opacity)[..., None]
    s = np.clip(src * brightness, 0.0, 1.0)
    if mode == "screen":
        return 1.0 - (1.0 - base) * (1.0 - a * s)
    if mode == "over":
        return base * (1.0 - a) + s * a
    raise ValueError(f"Unknown blend mode {mode!r} (use 'screen' or 'over')")


def grade(rgb: np.ndarray, contrast: float, saturation: float) -> np.ndarray:
    out = (rgb - 0.5) * contrast + 0.5
    lum = luminance(out)[..., None]
    out = lum + (out - lum) * saturation
    return np.clip(out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Hubble images
# ---------------------------------------------------------------------------
def load_rgb(path: Path, max_side: int) -> np.ndarray:
    """Read an 8-bit image as float RGB, shrinking huge files while still uint8."""
    bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if bgr is None:
        raise IOError(f"could not read {path}")
    h, w = bgr.shape[:2]
    if max(h, w) > max_side:
        f = max_side / max(h, w)
        bgr = cv2.resize(bgr, (round(w * f), round(h * f)), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0


IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff")


def resolve_image(file: str) -> Path | None:
    """The configured path itself, or the same stem with a known image extension."""
    path = ROOT / file
    if path.is_file():
        return path
    for ext in IMAGE_EXTS:
        for cand in (path.with_name(path.name + ext), path.with_name(path.name + ext.upper())):
            if cand.is_file():
                return cand
    return None


def apply_crop(rgb: np.ndarray, crop) -> np.ndarray:
    """crop = [left, top, right, bottom] as fractions of width/height."""
    if not crop:
        return rgb
    h, w = rgb.shape[:2]
    l, t, r, b = (float(c) for c in crop)
    return rgb[int(round(t * h)):int(round(b * h)), int(round(l * w)):int(round(r * w))]


def prepare_images(entries: list[dict], defaults: dict, overlay_max: int):
    """Load, crop and feather every available Hubble image.

    Returns a list of dicts with the image at overlay resolution (rgb, alpha),
    its Placement on the sky and the merged options.
    """
    prepared = []
    for i, entry in enumerate(entries):
        opts = {**defaults, **entry}
        key = opts.get("key", f"image{i}")
        path = resolve_image(opts["file"])
        if path is None:
            print(f"  ! skipping {key}: {opts['file']}(.jpg/.png/.tif) not found")
            continue
        try:
            rgb = load_rgb(path, overlay_max * 2)
        except IOError as exc:
            print(f"  ! skipping {key}: {exc}")
            continue
        rgb = apply_crop(rgb, opts.get("crop"))
        rgb, alpha = prepare_image(rgb, opts, seed=i, max_side=overlay_max)
        p = Placement(ra=float(opts["ra"]), dec=float(opts["dec"]), size_deg=float(opts["size_deg"]),
                      img_w=rgb.shape[1], img_h=rgb.shape[0], rotation_deg=float(opts["rotation_deg"]))
        prepared.append({"key": key, "label": opts.get("name", key), "opts": opts,
                         "rgb": rgb, "alpha": alpha, "placement": p})
    return prepared


def composite(sky: np.ndarray, item: dict) -> None:
    """Gnomonically reproject one prepared image and blend it into ``sky`` in place."""
    H, W = sky.shape[:2]
    opts, p0 = item["opts"], item["placement"]
    # Pre-shrink to roughly `supersample` source px per output px (anti-aliasing).
    stretch = 1.0 / max(np.cos(np.radians(min(abs(p0.dec), 80.0))), 0.2)
    max_side = max(64, int(round(p0.size_deg / 360.0 * W * stretch * opts["supersample"])))
    rgb, alpha = item["rgb"], item["alpha"]
    if max(rgb.shape[:2]) > max_side:
        f = max_side / max(rgb.shape[:2])
        size = (max(2, round(rgb.shape[1] * f)), max(2, round(rgb.shape[0] * f)))
        rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
        alpha = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)
    p = Placement(ra=p0.ra, dec=p0.dec, size_deg=p0.size_deg, img_w=rgb.shape[1],
                  img_h=rgb.shape[0], rotation_deg=p0.rotation_deg)
    rows, cols, patch_rgb, patch_a = reproject(rgb, alpha, p, W, H)
    idx = np.ix_(rows, cols)
    sky[idx] = blend(sky[idx], patch_rgb, patch_a, opts["blend"],
                     float(opts["opacity"]), float(opts["brightness"]))


def save_overlay(item: dict, folder: Path, quality: int) -> Path:
    """Write the image with its feathered alpha as an RGBA WebP."""
    folder.mkdir(parents=True, exist_ok=True)
    rgba = np.dstack([item["rgb"], item["alpha"]])
    bgra = (np.clip(rgba, 0, 1)[..., [2, 1, 0, 3]] * 255.0 + 0.5).astype(np.uint8)
    path = folder / f"{item['key']}.webp"
    cv2.imwrite(str(path), bgra, [cv2.IMWRITE_WEBP_QUALITY, int(quality)])
    return path


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def write_web_data(cfg: dict, prepared: list[dict], overlays: dict, sky_jpg: Path, inline: bool):
    """objects.json (metadata) and sky_data.js (metadata + optional inlined images)."""
    out = cfg["output"]
    objects = []
    for item in prepared:
        o, p = item["opts"], item["placement"]
        obj = {"key": item["key"], "name": o.get("name", item["key"]),
               "designation": o.get("designation", ""), "ra": p.ra, "dec": p.dec,
               "size_deg": p.size_deg, "rotation_deg": p.rotation_deg,
               "aspect": round(p.img_w / p.img_h, 5),
               "opacity": float(o["opacity"]), "brightness": float(o["brightness"]),
               "blend": o["blend"]}
        if item["key"] in overlays:
            obj["overlay"] = overlays[item["key"]].relative_to(sky_jpg.parent).as_posix()
        objects.append(obj)
    (ROOT / out["objects_json"]).write_text(json.dumps(objects, indent=2), encoding="utf-8")

    data = {"objects": [dict(o) for o in objects],
            "home": cfg.get("home"),
            "credit": CREDIT.format(author=cfg.get("author", "<author>"))}
    if inline:
        data["texture"] = "data:image/jpeg;base64," + base64.b64encode(sky_jpg.read_bytes()).decode("ascii")
        for o in data["objects"]:
            if "overlay" in o:
                raw = (sky_jpg.parent / o["overlay"]).read_bytes()
                o["overlay"] = "data:image/webp;base64," + base64.b64encode(raw).decode("ascii")
    js = ("// Generated by pipeline/build_sky.py - do not edit.\n"
          "// Loaded with a plain <script> tag so it also works from file:// (Lively).\n"
          "window.SKY_DATA = " + json.dumps(data) + ";\n")
    path = ROOT / out["sky_data_js"]
    path.write_text(js, encoding="utf-8")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--inline-texture", dest="inline", action="store_true", default=None,
                   help="embed the textures as base64 in wallpaper/sky_data.js (works from file://)")
    g.add_argument("--no-inline-texture", dest="inline", action="store_false")
    args = ap.parse_args(argv)

    t0 = time.perf_counter()
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    out = cfg["output"]
    W = int(out["width"])
    W += W % 2
    inline = out.get("inline_texture", True) if args.inline is None else args.inline
    use_overlays = out.get("overlays", True)

    print("Galaxy Sphere - building sky texture")
    try:
        sm_path = find_starmap(cfg["starmap"]["candidates"], ROOT)
    except StarmapMissing as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  star map: {sm_path.name}")
    sky = load_starmap(sm_path, cfg["starmap"].get("tonemap", {}), W)
    H = sky.shape[0]

    overlay_max = int(out.get("overlay_max_side", 2560))
    prepared = prepare_images(cfg.get("hubble") or [], cfg.get("hubble_defaults", {}), overlay_max)

    # The preview always shows the images composited; sky.jpg only when they
    # are baked in (overlays off) - otherwise the browser draws them sharp on top.
    preview_sky = sky.copy()
    overlays = {}
    sky_jpg = ROOT / out["sky_jpg"]
    for item in prepared:
        composite(preview_sky, item)
        if use_overlays:
            overlays[item["key"]] = save_overlay(item, sky_jpg.parent / out.get("overlays_dir", "overlays"),
                                                 int(out.get("overlay_quality", 90)))
        else:
            composite(sky, item)
        p = item["placement"]
        cx, cy = radec_to_pixel(p.ra, p.dec, W, H)
        print(f"  + {item['key']:<10} RA {p.ra:7.2f}  Dec {p.dec:+6.2f}  size {p.size_deg:4.1f} deg"
              f"  rot {p.rotation_deg:+6.1f}  -> centre px ({float(cx) % W:6.0f}, {float(cy):5.0f})"
              f"  [{p.img_w}x{p.img_h}]")

    gcfg = cfg.get("grade", {})
    if gcfg.get("enabled"):
        sky = grade(sky, float(gcfg.get("contrast", 1.0)), float(gcfg.get("saturation", 1.0)))
        preview_sky = grade(preview_sky, float(gcfg.get("contrast", 1.0)), float(gcfg.get("saturation", 1.0)))

    sky_jpg.parent.mkdir(parents=True, exist_ok=True)
    bgr = cv2.cvtColor((np.clip(sky, 0, 1) * 255.0 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)
    cv2.imwrite(str(sky_jpg), bgr, [cv2.IMWRITE_JPEG_QUALITY, int(out["jpeg_quality"])])

    preview = ROOT / out["preview_png"]
    save_preview(preview_sky, [(d["label"], d["placement"]) for d in prepared], preview,
                 int(out["preview_width"]))

    data_js = write_web_data(cfg, prepared, overlays, sky_jpg, inline)

    print(f"\n  placed {len(prepared)} of {len(cfg.get('hubble') or [])} images"
          f" ({'as sharp overlays' if use_overlays else 'baked into sky.jpg'})")
    print(f"  sky.jpg     {W}x{H}, {sky_jpg.stat().st_size / 1e6:.1f} MB  -> {_rel(sky_jpg)}")
    if overlays:
        mb = sum(f.stat().st_size for f in overlays.values()) / 1e6
        print(f"  overlays    {len(overlays)} WebP, {mb:.1f} MB  -> {_rel(next(iter(overlays.values())).parent)}")
    print(f"  preview.png -> {_rel(preview)}")
    note = f"textures inlined, {data_js.stat().st_size / 1e6:.1f} MB" if inline else "textures NOT inlined"
    print(f"  sky_data.js -> {_rel(data_js)} ({note})")
    if inline and data_js.stat().st_size > 25e6:
        print("  ! sky_data.js is large; the wallpaper will take a moment to start")
    print(f"  done in {time.perf_counter() - t0:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
