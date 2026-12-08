# Galaxy Sphere: an interactive 360° sky wallpaper for Windows

You stand inside a sphere of real sky. Move the mouse and the view turns: left to right is a full 360° spin, up and down tilts. The base sky is NASA's full-sky star map, and fourteen telescope images are blended in at their **true sky positions and orientations**: seven from Hubble, four from the James Webb Space Telescope and three from NASA's new **Nancy Grace Roman Space Telescope** (its first images, released December 2026). Turning around means finding the Lagoon Nebula, the Bubble Nebula, Stephan's Quintet, the Orion Nebula, the Tarantula Nebula and others where they really are.

It runs as a web wallpaper (HTML + Three.js) inside [Lively Wallpaper](https://github.com/rocksdanister/lively).

![Full-sky preview with the fourteen images placed](preview.png)

### Controls

| Input | What it does |
|---|---|
| Move the cursor | Left edge to right edge = a full 360° turn; up and down tilts (±55°) |
| Mouse wheel | Zooms toward the point under the cursor (70° down to 14° field of view) |
| Double-click | Toggles between zoomed in and normal |
| Leave the mouse still for 6 s | The view glides back to the home view (Lagoon Nebula) and zooms out |

When you move the mouse again, control continues from the current view, so it never jumps. The home object is set by `home.key` in `config.yaml`. The timings live in `CONFIG` at the top of `wallpaper/main.js`.

---

## 1. Download the assets (4K)

Everything is built at **4096 × 2048**. Put files exactly where shown.

### Star map: NASA SVS Deep Star Maps 2020

1. Open <https://svs.gsfc.nasa.gov/4851>.
2. Download the **celestial-coordinates 4K EXR**: `starmap_2020_4k.exr` (4096 × 2048, OpenEXR, linear HDR).
3. Save it as `assets/starmap/starmap_2020_4k.exr`.

A regular equirectangular JPG/PNG also works (`assets/starmap/starmap.jpg`). It is assumed to be sRGB already and is not tone-mapped.

### Hubble images: ESA/Hubble

Save each file in `assets/hubble/` under the name shown. The extension can be `.jpg`, `.png` or `.tif`. Pick the **4K** option where the page offers one.

| Save as | Object | Page | Download option |
|---|---|---|---|
| `lagoon.jpg` | Lagoon Nebula (M8) | <https://esahubble.org/images/heic1808a/> | Publication JPEG (3173 × 4000) |
| `sombrero.tif` | Sombrero Galaxy (M104) | <https://esahubble.org/images/opo0328a/> | Publication TIFF 4K (18.5 MB) |
| `whirlpool.tif` | Whirlpool Galaxy (M51) | <https://esahubble.org/images/heic0506a/> | Publication TIFF 4K (25.3 MB) |
| `bubble.jpg` | Bubble Nebula (NGC 7635) | <https://esahubble.org/images/heic1608a/> | Publication JPEG (4000 × 3799) |
| `veil.jpg` | Veil Nebula (NGC 6960) | <https://esahubble.org/images/heic1520a/> | Publication JPEG (4000 × 2667) |
| `ngc2525.jpg` | Barred spiral NGC 2525 | <https://esahubble.org/images/heic2018b/> | Publication JPEG (3657 × 3920) |
| `cigar.jpg` | Cigar Galaxy (M82) | <https://esahubble.org/images/heic0604a/> | Publication JPEG (4000 × 3116) |

### Webb images: ESA/Webb

Save each file in `assets/webb/`. Use the **Publication JPEG** (4000 px) on each page.

| Save as | Object | Page |
|---|---|---|
| `rhooph.jpg` | Rho Ophiuchi cloud complex | <https://esawebb.org/images/weic2316a/> |
| `tarantula.jpg` | Tarantula Nebula (30 Doradus) | <https://esawebb.org/images/weic2212a/> |
| `cartwheel.jpg` | Cartwheel Galaxy | <https://esawebb.org/images/weic2211a/> |
| `stephan.jpg` | Stephan's Quintet | <https://esawebb.org/images/weic2208a/> |

The Tarantula page lists no orientation; its rotation comes from the AVM metadata embedded in the image (`Spatial.Rotation`).

### Roman Space Telescope images: NASA

Save each file in `assets/roman/`. The full-resolution JPEGs are large (20–40 MB); the pipeline shrinks them to 2048 px.

| Save as | Object | Page | Direct download |
|---|---|---|---|
| `orion.jpg` | Orion Nebula (M42) | <https://science.nasa.gov/asset/roman/orion-nebula/> | <https://assets.science.nasa.gov/content/dam/science/missions/rst/releases/2026/12/STScI-01M912197P56F57W76FA1F75HH.jpg> |
| `carina.jpg` | Carina Nebula Complex (NGC 3324 region) | <https://science.nasa.gov/asset/roman/carina-nebula-complex/> | <https://assets.science.nasa.gov/content/dam/science/missions/rst/releases/2026/12/STScI-01M9127D0NP9VQR3GVYXKY7AYM.jpg> |
| `fornax.jpg` | Fornax A (NGC 1316) | <https://science.nasa.gov/asset/roman/fornax-a/> | <https://assets.science.nasa.gov/content/dam/science/missions/rst/releases/2026/12/STScI-01M90ZZTSTZEH4SZN6SVCJZVN4.jpg> |

Roman images are published without a north arrow. Their rotation and centre in `config.yaml` were found by matching the bright stars in each image to the Gaia DR3 catalogue.

Any missing image is skipped with a warning.

## 2. Build the sky texture

```powershell
pip install -r requirements.txt
```

```powershell
python -m pipeline.build_sky
```

This writes:

- `wallpaper/sky.jpg`: the 4096 × 2048 texture.
- `preview.png`: a 2048 × 1024 map with an RA/Dec grid and an outline and label for every image. **Check this first** to confirm placement.
- `wallpaper/objects.json`: names and positions, used by the label mode.
- `wallpaper/sky_data.js`: the texture as a base64 data URI, plus the objects and the credit line (see [Local files](#local-files-and-lively)).

If the star map looks too dark or too bright, adjust `starmap.tonemap.exposure` (and `black_point`) in `config.yaml`, then rebuild.

Run the tests with `python -m pytest`.

## 3. Try it in a browser

```powershell
python -m http.server 8000 --directory wallpaper
```

Open <http://localhost:8000>. In the browser console, `galaxySphere.lookAt(189.997, -11.623)` turns the view to the Sombrero Galaxy.

## 4. Install in Lively

1. Install Lively Wallpaper from the Microsoft Store or from [GitHub releases](https://github.com/rocksdanister/lively/releases).
2. In Lively, click **+ (Add Wallpaper)**, choose **wallpaper/index.html**, and apply it.
3. **Turn on mouse input:** Settings → Wallpaper → **Wallpaper Input → Mouse**. Without this, the cursor does nothing.
4. The desktop only receives cursor movement when no window covers it. When the desktop is covered, the sky drifts slowly on its own after 8 seconds without mouse movement.

### Local files and Lively

Chromium-based engines treat a `file://` page as a unique origin, so a WebGL texture loaded from `sky.jpg` is blocked as cross-origin. To avoid this, the pipeline writes `sky_data.js` by default, with the texture embedded as a data URI and loaded through a plain `<script>` tag, which works from `file://`. At 4K this file is about 4–6 MB. You can turn it off with `output.inline_texture: false` or `--no-inline-texture`; the page then loads `sky.jpg` and needs to be served over http.

## 5. Add your own Hubble image

Add an entry to `hubble:` in `config.yaml`:

```yaml
  - key: lagoon
    name: "Lagoon Nebula"
    designation: "M8"
    file: assets/hubble/lagoon        # .jpg / .png / .tif
    ra: 270.92                         # J2000 degrees, from the image page's "Coordinates"
    dec: -24.38
    size_deg: 14                       # display size of the longer side (deliberately exaggerated)
    rotation_deg: 0                    # ESA "North is X° right of vertical" -> +X, "left" -> -X
    credit: "..."
```

Then rebuild. Per-image overrides of anything in `hubble_defaults` also work, for example `feather`, `blend`, `opacity`, `brightness` and `suppress_background`.

## 6. How it works

```
           Dec +90
   ┌───────────────────────────────┐      equirectangular sky.jpg (2:1)
   │  RA 180 ◄── RA increases ──── │      RA 0h at the centre, RA grows to the LEFT
   │          ·   M51    ·        │      (the sky as seen from inside)
   │      ·     ┌──┐   ·     ·    │
   │  ·  Carina │  │ ◄ gnomonic patch, warped to fit
   │            └──┘              │
   └───────────────────────────────┘
           Dec -90
                │  wrapped onto
                ▼
            .-~~~~~~-.
          /    ☆   ✦   \        SphereGeometry(500) with scale(-1, 1, 1)
         |  ✦   (◉)  ☆  |       → texture viewed from INSIDE, not mirrored
          \   ☆    ✦   /        camera at the centre, rotation order YXZ
            `-.____.-´

   cursor x: left edge … right edge  →  yaw  +180° … −180°   (one full turn)
   cursor y: top … bottom            →  pitch +55° … −55°   (clamped)
```

- **Equirectangular map.** Each pixel is a fixed step in RA and Dec: `RA = (0.5 − x/W)·360`, `Dec = 90 − (y/H)·180`. The left/right seam is at RA 180°, and patches that cross it are split across both edges with no gap.
- **Gnomonic reprojection.** A Hubble image is a flat picture of a small patch of sky, which is a tangent plane. For every output pixel near the patch, the pipeline converts (x, y) to (RA, Dec), projects that onto the plane tangent at the image centre, rotates by the image's position angle, scales to image pixels, and samples bilinearly. This is vectorised with NumPy and `cv2.remap`. Pasting the image straight into the map would distort it badly near the poles, while this keeps Carina (Dec −60°) looking right on the sphere.
- **Feathering.** The alpha mask is a distance-transform falloff with smoothstep and a low-frequency noise wobble, so there are no rectangular edges. It is multiplied by a luminance mask so the image's own black sky doesn't cover the stars. Blending uses `screen` by default.
- **Sharp image layers.** By default (`output.overlays: true`), the Hubble images are *not* baked into the 4K `sky.jpg`. Each one is exported as an RGBA WebP (up to 2048 px, with the feathered alpha), and the browser draws it as a flat quad touching the sky sphere at the object's position. Seen from the centre of the sphere, a flat tangent plane *is* the gnomonic projection, so the images can be large and stay sharp when zoomed, while the star map stays at 4K. They are blended with "screen" in display space, the same as the pipeline. Nebulae that sit on the bright Milky Way (Lagoon, Rho Ophiuchi) use `blend: over` instead, so they keep their colour. `preview.png` still shows the composited result.
- **Front end.** A Three.js sphere viewed from inside, with eased cursor-to-angle mapping (`1 − (1 − ease)^(dt·60)`, the same feel at 30 and 144 fps), an idle drift, an optional twinkle layer, and rendering paused while the page is hidden.

Settings live in `config.yaml` (pipeline) and the `CONFIG` object at the top of `wallpaper/main.js` (field of view, easing, tilt, idle drift, twinkle, labels).

## 7. Credits and licenses

- **Star map:** NASA/Goddard Space Flight Center Scientific Visualization Studio, *Deep Star Maps 2020*, <https://svs.gsfc.nasa.gov/4851>. Follow the credit guidance on that page.
- **Hubble images** (ESA/Hubble, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Credits as given on each page:
  - Lagoon Nebula: NASA, ESA, STScI
  - Bubble Nebula: NASA, ESA, Hubble Heritage Team
  - Veil Nebula: NASA, ESA, Hubble Heritage Team
  - NGC 2525: ESA/Hubble & NASA, A. Riess and the SH0ES team. Acknowledgment: Mahdi Zamani
  - Sombrero Galaxy: NASA/ESA and The Hubble Heritage Team (STScI/AURA)
  - Whirlpool Galaxy: NASA, ESA, S. Beckwith (STScI), and The Hubble Heritage Team (STScI/AURA)
  - Cigar Galaxy: NASA, ESA and the Hubble Heritage Team (STScI/AURA). Acknowledgment: J. Gallagher (University of Wisconsin), M. Mountain (STScI) and P. Puxley (NSF)

  The images have been **cropped, feathered and reprojected by Rohan**.
- **Webb images** (ESA/Webb, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Credits as given on each page:
  - Rho Ophiuchi: NASA, ESA, CSA, STScI, K. Pontoppidan (STScI), A. Pagan (STScI)
  - Tarantula Nebula, Cartwheel Galaxy, Stephan's Quintet: NASA, ESA, CSA, STScI
- **Roman Space Telescope images** (NASA, public domain). Credits as given on each page:
  - Orion Nebula: NASA, STScI, Caltech/IPAC; Image Processing: Joseph DePasquale (STScI), Robert Hurt (Caltech/IPAC), Alyssa Pagan (STScI), Dario Fadda (STScI), Maxime Rizzo (NASA-GSFC)
  - Carina Nebula Complex: NASA, STScI, Caltech/IPAC; Image Processing: Joseph DePasquale (STScI), Alyssa Pagan (STScI), Robert Hurt (Caltech/IPAC), Dario Fadda (STScI), Maxime Rizzo (NASA-GSFC)
  - Fornax A: NASA, STScI, Caltech/IPAC; Image Processing: Alyssa Pagan (STScI), Joseph DePasquale (STScI), Robert Hurt (Caltech/IPAC), Dario Fadda (STScI), Maxime Rizzo (NASA-GSFC)
- NASA-only Hubble images are public domain, but still credit NASA.
- **three.js** r159: MIT license, vendored in `wallpaper/vendor/`.
- The on-screen credit line is generated from `author` in `config.yaml`.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| Black screen, message about the texture | Run `python -m pipeline.build_sky`. Opened as a local file? Keep `inline_texture: true` so `sky_data.js` embeds the texture. |
| Low fps | Lower `MAX_PIXEL_RATIO` in `main.js` to 1, or set `TWINKLE: false`. |
| Sky looks mirrored | Make sure `geometry.scale(-1, 1, 1)` is still in `main.js`. Text on the images should read normally. |
| An image is in the wrong place or rotated | Check `preview.png` and the RA/Dec/`rotation_deg` values against the image page's Coordinates section. |
| Wheel zoom does nothing in Lively | Some Lively versions only forward mouse movement and clicks. Use double-click to zoom instead. |
| Cursor does nothing in Lively | Settings → Wallpaper → Wallpaper Input → **Mouse**, and make sure no window covers the desktop. |
| Star map too dark or washed out | Tune `starmap.tonemap.exposure`, `black_point` and `reinhard_white`. |
