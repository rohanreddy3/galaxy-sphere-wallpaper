/*
 * Galaxy Sphere Wallpaper
 * The viewer sits at the centre of a textured sphere (the sky, seen from the
 * inside). Hubble images are drawn as separate sharp layers: flat quads that
 * touch the sphere at the object's position, which is exactly the gnomonic
 * (tangent-plane) projection the images were taken in.
 *
 *   cursor left edge -> right edge  = one full 360 deg turn
 *   cursor top -> bottom            = tilt, clamped to +/-55 deg
 *   mouse wheel                     = zoom towards the point under the cursor
 *   double-click                    = toggle zoom
 *   cursor idle for a few seconds   = glide back to the home view (Pillars of Creation)
 */
(function () {
  'use strict';

  // ---------------------------------------------------------------------------
  // Settings (every tunable number lives here)
  // ---------------------------------------------------------------------------
  const CONFIG = {
    FOV_DEG: 70,                   // normal (zoomed-out) vertical field of view
    SPHERE_RADIUS: 500,
    SPHERE_SEGMENTS: [96, 64],     // width, height
    OVERLAY_DISTANCE: 495,         // image layers sit just inside the sky sphere
    MAX_PIXEL_RATIO: 2,
    TEXTURE_URL: 'sky.jpg',        // used when sky_data.js has no inlined texture

    HOME: { RA: 270.91, DEC: -24.38 }, // fallback home view (Lagoon Nebula); sky_data.js may override
    YAW_RANGE_RAD: Math.PI,        // +/- -> left..right edge = 2*PI = 360 deg (at normal zoom)
    PITCH_RANGE_RAD: 0.96,         // cursor at top/bottom edge (~55 deg)
    MAX_PITCH_DEG: 55,             // hard clamp: reaches M82 at Dec +70 while keeping the pole off-centre
    EASE: 0.05,                    // fraction of the remaining distance covered per 60 Hz frame

    IDLE_SECONDS: 6,               // no input for this long -> return home
    HOME_EASE: 0.025,              // slower, gentler glide back home

    ZOOM_MIN_FOV_DEG: 14,          // most zoomed-in field of view
    ZOOM_WHEEL_SPEED: 0.0015,      // per wheel delta unit
    ZOOM_EASE: 0.12,
    ZOOM_DOUBLE_CLICK_FOV_DEG: 28, // double-click zooms to this (and back)

    OVERLAY_FADE_SECONDS: 1.2,

    TWINKLE: true,
    TWINKLE_COUNT: 1500,
    TWINKLE_RADIUS: 490,
    TWINKLE_OPACITY: 0.35,
    TWINKLE_SIZE: [1.0, 2.6],      // px, before pixel ratio

    TAGS: true,                    // small name caption under every Hubble image
    TAG_BOTTOM: 0.72,              // caption sits this far from the image centre to its lowest on-screen corner
    TAG_GAP_PX: 6,
    TAG_MAX_OPACITY: 0.85,
    TAG_EDGE_FADE: 0.12,           // fade captions out near the screen edges (fraction of width/height)

    LABELS: false,                 // fade in an object's name when it is near the screen centre
    LABEL_ANGLE_DEG: 9,
    LABEL_FADE_SECONDS: 0.6,

    CREDIT: 'Star map: NASA/Goddard SVS · Images: NASA Roman, ESA/Hubble, ESA/Webb & NASA · Composited by Rohan',
  };

  const DEG = Math.PI / 180;
  const TAU = Math.PI * 2;
  const DATA = window.SKY_DATA || {};
  const stage = document.getElementById('stage');
  const labelEl = document.getElementById('label');
  const messageEl = document.getElementById('message');
  document.getElementById('credit').textContent = DATA.credit || CONFIG.CREDIT;

  const textureSrc = DATA.texture || CONFIG.TEXTURE_URL;
  const objectsData = DATA.objects || [];

  // ---------------------------------------------------------------------------
  // WebGL availability -> static fallback
  // ---------------------------------------------------------------------------
  function webglAvailable() {
    try {
      const c = document.createElement('canvas');
      return !!(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')));
    } catch (e) {
      return false;
    }
  }

  if (!window.THREE || !webglAvailable()) {
    document.body.classList.add('no-webgl');
    document.body.style.backgroundImage = 'url("' + textureSrc + '")';
    return;
  }

  // ---------------------------------------------------------------------------
  // Sky directions
  // The pipeline writes RA increasing to the left with RA 0 at u = 0.5, i.e.
  // u = 0.5 - RA/360. Three's SphereGeometry puts u at angle phi = 2*PI*u; with
  // the geometry mirrored by scale(-1, 1, 1) a texel (u, Dec) ends up at
  //   (cos Dec cos phi, sin Dec, cos Dec sin phi).
  // ---------------------------------------------------------------------------
  function raDecToVector(raDeg, decDeg) {
    const phi = TAU * (0.5 - raDeg / 360);
    const dec = decDeg * DEG;
    return new THREE.Vector3(Math.cos(dec) * Math.cos(phi), Math.sin(dec), Math.cos(dec) * Math.sin(phi));
  }

  // Camera yaw (rotation about +Y, YXZ order) that faces a given RA.
  // A yaw of 0 looks down -Z; forward = (-sin yaw, 0, -cos yaw).
  function yawForRA(raDeg) {
    return -(TAU * (0.5 - raDeg / 360) + Math.PI / 2);
  }

  function clamp(x, lo, hi) { return Math.max(lo, Math.min(hi, x)); }

  // ---------------------------------------------------------------------------
  // Renderer, scene, camera
  // ---------------------------------------------------------------------------
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setClearColor(0x000000, 1);
  stage.appendChild(renderer.domElement);

  let twinkle = null; // created below; referenced by resize()
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(CONFIG.FOV_DEG, 1, 0.1, CONFIG.SPHERE_RADIUS * 2);
  camera.rotation.order = 'YXZ';
  const maxAnisotropy = renderer.capabilities.getMaxAnisotropy();

  function resize() {
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, CONFIG.MAX_PIXEL_RATIO));
    renderer.setSize(window.innerWidth, window.innerHeight, false);
    camera.aspect = window.innerWidth / Math.max(1, window.innerHeight);
    camera.updateProjectionMatrix();
    if (twinkle) twinkle.material.uniforms.uPixelRatio.value = renderer.getPixelRatio();
  }
  window.addEventListener('resize', resize);
  // DPI changes (moving between monitors) don't always fire 'resize'.
  (function watchDpr() {
    const mq = window.matchMedia('(resolution: ' + window.devicePixelRatio + 'dppx)');
    const onChange = function () { resize(); watchDpr(); };
    if (mq.addEventListener) mq.addEventListener('change', onChange, { once: true });
  })();

  // ---------------------------------------------------------------------------
  // Sky sphere
  // ---------------------------------------------------------------------------
  const geometry = new THREE.SphereGeometry(CONFIG.SPHERE_RADIUS, CONFIG.SPHERE_SEGMENTS[0], CONFIG.SPHERE_SEGMENTS[1]);
  geometry.scale(-1, 1, 1); // view the texture from inside, un-mirrored
  const material = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const sky = new THREE.Mesh(geometry, material);
  sky.renderOrder = 0;
  scene.add(sky);

  let ready = false;
  new THREE.TextureLoader().load(
    textureSrc,
    function (tex) {
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAnisotropy;
      tex.wrapS = THREE.RepeatWrapping;        // seamless filtering across the u = 0/1 edge
      tex.generateMipmaps = true;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      material.map = tex;
      material.color.set(0xffffff);
      material.needsUpdate = true;
      ready = true;
      renderer.render(scene, camera);           // upload before fading in
      requestAnimationFrame(function () { renderer.domElement.classList.add('ready'); });
    },
    undefined,
    function () {
      messageEl.hidden = false;
      messageEl.textContent = location.protocol === 'file:'
        ? 'Could not load the sky texture from a local file. Rebuild with ' +
          '"python -m pipeline.build_sky --inline-texture" so sky_data.js embeds it.'
        : 'Could not load ' + CONFIG.TEXTURE_URL + '. Run "python -m pipeline.build_sky" first.';
    }
  );

  // ---------------------------------------------------------------------------
  // Hubble image layers
  // Each image is a quad tangent to the sphere at (RA, Dec): viewed from the
  // centre that is exactly a gnomonic projection, so it needs no warping and
  // keeps its full resolution. Image "up" points North rotated towards East by
  // rotation_deg; East is to the viewer's left (sky seen from inside).
  // Blending is "screen" in display (sRGB) space, matching the pipeline.
  // ---------------------------------------------------------------------------
  const overlays = [];
  const overlayCorners = {};          // key -> [tl, tr, bl, br] world positions (for captions)

  function makeOverlay(o) {
    const D = CONFIG.OVERLAY_DISTANCE;
    const c = raDecToVector(o.ra, o.dec);
    const east = raDecToVector(o.ra + 0.01, o.dec).sub(c).normalize();
    const north = raDecToVector(o.ra, Math.min(o.dec + 0.01, 89.999)).sub(c).normalize();
    const r = (o.rotation_deg || 0) * DEG;
    const up = north.clone().multiplyScalar(Math.cos(r)).addScaledVector(east, Math.sin(r));
    const right = east.clone().multiplyScalar(-Math.cos(r)).addScaledVector(north, Math.sin(r));

    // size_deg is the angular size of the longer side.
    const halfLong = D * Math.tan((o.size_deg * DEG) / 2);
    const aspect = o.aspect || 1;
    const hw = aspect >= 1 ? halfLong : halfLong * aspect;
    const hh = aspect >= 1 ? halfLong / aspect : halfLong;
    const center = c.clone().multiplyScalar(D);

    const corner = function (sx, sy) {
      return center.clone().addScaledVector(right, sx * hw).addScaledVector(up, sy * hh);
    };
    const tl = corner(-1, 1), tr = corner(1, 1), bl = corner(-1, -1), br = corner(1, -1);
    overlayCorners[o.key] = [tl, tr, bl, br];
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(
      [tl.x, tl.y, tl.z, bl.x, bl.y, bl.z, tr.x, tr.y, tr.z, br.x, br.y, br.z], 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute([0, 1, 0, 0, 1, 1, 1, 0], 2));
    g.setIndex([0, 1, 2, 2, 1, 3]);

    const screen = (o.blend || 'screen') === 'screen';
    const m = new THREE.ShaderMaterial({
      uniforms: {
        map: { value: null },
        uOpacity: { value: 0 },
        uStrength: { value: (o.opacity == null ? 1 : o.opacity) * (o.brightness == null ? 1 : o.brightness) },
      },
      vertexShader: [
        'varying vec2 vUv;',
        'void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      ].join('\n'),
      fragmentShader: [
        'uniform sampler2D map; uniform float uOpacity; uniform float uStrength;',
        'varying vec2 vUv;',
        'void main() {',
        '  vec4 c = texture2D(map, vUv);',
        '  float a = c.a * uOpacity;',
        '  vec3 s = clamp(c.rgb * uStrength, 0.0, 1.0) * a;', // premultiplied
        '  gl_FragColor = vec4(s, a);',
        '}',
      ].join('\n'),
      transparent: true,
      depthTest: false,
      depthWrite: false,
      side: THREE.DoubleSide,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor,
      // screen: dst * (1 - src) + src      over: dst * (1 - a) + src
      blendDst: screen ? THREE.OneMinusSrcColorFactor : THREE.OneMinusSrcAlphaFactor,
    });
    const mesh = new THREE.Mesh(g, m);
    mesh.renderOrder = 1;
    mesh.visible = false;
    scene.add(mesh);
    const item = { mesh: mesh, fade: 0 };
    overlays.push(item);

    new THREE.TextureLoader().load(o.overlay, function (tex) {
      tex.colorSpace = THREE.NoColorSpace;      // blend in display space, like the pipeline
      tex.anisotropy = maxAnisotropy;
      tex.generateMipmaps = true;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      m.uniforms.map.value = tex;
      mesh.visible = true;
      item.loaded = true;
    });
  }

  objectsData.forEach(function (o) { if (o.overlay) makeOverlay(o); });

  // ---------------------------------------------------------------------------
  // Twinkle layer: a few subtle points just inside the sky sphere
  // ---------------------------------------------------------------------------
  if (CONFIG.TWINKLE) {
    const n = CONFIG.TWINKLE_COUNT;
    const pos = new Float32Array(n * 3);
    const size = new Float32Array(n);
    const phase = new Float32Array(n);
    const speed = new Float32Array(n);
    const v = new THREE.Vector3();
    for (let i = 0; i < n; i++) {
      v.randomDirection().multiplyScalar(CONFIG.TWINKLE_RADIUS);
      pos.set([v.x, v.y, v.z], i * 3);
      const r = Math.random();
      size[i] = CONFIG.TWINKLE_SIZE[0] + (CONFIG.TWINKLE_SIZE[1] - CONFIG.TWINKLE_SIZE[0]) * r * r;
      phase[i] = Math.random() * TAU;
      speed[i] = 0.6 + Math.random() * 1.8;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('aSize', new THREE.BufferAttribute(size, 1));
    g.setAttribute('aPhase', new THREE.BufferAttribute(phase, 1));
    g.setAttribute('aSpeed', new THREE.BufferAttribute(speed, 1));
    const m = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uPixelRatio: { value: 1 },
        uOpacity: { value: CONFIG.TWINKLE_OPACITY },
      },
      vertexShader: [
        'attribute float aSize; attribute float aPhase; attribute float aSpeed;',
        'uniform float uTime; uniform float uPixelRatio;',
        'varying float vTwinkle;',
        'void main() {',
        '  vTwinkle = 0.55 + 0.45 * sin(uTime * aSpeed + aPhase);',
        '  gl_PointSize = aSize * uPixelRatio;',
        '  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);',
        '}',
      ].join('\n'),
      fragmentShader: [
        'uniform float uOpacity; varying float vTwinkle;',
        'void main() {',
        '  float d = length(gl_PointCoord - 0.5);',
        '  float a = smoothstep(0.5, 0.0, d) * vTwinkle * uOpacity;',
        '  gl_FragColor = vec4(vec3(0.85, 0.9, 1.0) * a, a);',
        '}',
      ].join('\n'),
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    twinkle = new THREE.Points(g, m);
    twinkle.renderOrder = 2;
    scene.add(twinkle);
  }

  resize();

  // ---------------------------------------------------------------------------
  // Labels (optional)
  // ---------------------------------------------------------------------------
  const labelObjects = objectsData.map(function (o) {
    return { text: o.designation ? o.name + ' · ' + o.designation : o.name, dir: raDecToVector(o.ra, o.dec) };
  });
  let labelOpacity = 0;
  const forward = new THREE.Vector3();
  const cosLabel = Math.cos(CONFIG.LABEL_ANGLE_DEG * DEG);

  function updateLabel(dt) {
    camera.getWorldDirection(forward);
    let best = null;
    let bestDot = cosLabel;
    for (let i = 0; i < labelObjects.length; i++) {
      const d = labelObjects[i].dir.dot(forward);
      if (d > bestDot) { bestDot = d; best = labelObjects[i]; }
    }
    if (best && labelEl.textContent !== best.text && labelOpacity < 0.05) labelEl.textContent = best.text;
    const target = best && labelEl.textContent === best.text ? 1 : 0;
    labelOpacity += (target - labelOpacity) * (1 - Math.exp(-dt / CONFIG.LABEL_FADE_SECONDS * 3));
    labelEl.style.opacity = (labelOpacity * 0.8).toFixed(3);
  }

  // ---------------------------------------------------------------------------
  // Name captions under each image (HTML, positioned by projecting the object)
  // ---------------------------------------------------------------------------
  const tagLayer = document.getElementById('tags');
  const tags = CONFIG.TAGS ? objectsData.map(function (o) {
    const el = document.createElement('div');
    el.className = 'tag';
    const name = document.createElement('span');
    name.className = 'tag-name';
    name.textContent = o.name;
    el.appendChild(name);
    if (o.designation) {
      const des = document.createElement('span');
      des.className = 'tag-designation';
      des.textContent = o.designation;
      el.appendChild(des);
    }
    tagLayer.appendChild(el);
    return { el: el, dir: raDecToVector(o.ra, o.dec), corners: overlayCorners[o.key], size: o.size_deg, fade: 0 };
  }) : [];
  const tagPos = new THREE.Vector3();
  const camDir = new THREE.Vector3();

  function updateTags(dt) {
    const W = window.innerWidth, H = window.innerHeight;
    const tanHalf = Math.tan(fov * DEG / 2);
    camera.getWorldDirection(camDir);
    const edge = CONFIG.TAG_EDGE_FADE;
    for (let i = 0; i < tags.length; i++) {
      const t = tags[i];
      let target = 0, x = 0, y = 0;
      if (ready && t.dir.dot(camDir) > 0.05) {
        tagPos.copy(t.dir).multiplyScalar(CONFIG.OVERLAY_DISTANCE).project(camera);
        x = (tagPos.x + 1) / 2 * W;
        const cy = (1 - tagPos.y) / 2 * H;
        // Place below the image: towards its lowest projected corner, so the
        // caption follows the image's real on-screen shape, rotation and zoom.
        let bottom = cy + Math.tan(t.size * 0.3 * DEG) / tanHalf * (H / 2);
        if (t.corners) {
          bottom = -Infinity;
          for (let j = 0; j < 4; j++) {
            tagPos.copy(t.corners[j]).project(camera);
            bottom = Math.max(bottom, (1 - tagPos.y) / 2 * H);
          }
        }
        y = cy + (bottom - cy) * CONFIG.TAG_BOTTOM + CONFIG.TAG_GAP_PX;
        const fx = Math.min(x / W, 1 - x / W) / edge;
        const fy = Math.min(y / H, 1 - y / H) / edge;
        target = clamp(Math.min(fx, fy), 0, 1);
      }
      t.fade += (target - t.fade) * (1 - Math.exp(-dt / 0.25));
      if (t.fade < 0.01) {
        if (t.el.style.visibility !== 'hidden') t.el.style.visibility = 'hidden';
        continue;
      }
      t.el.style.visibility = 'visible';
      t.el.style.opacity = (t.fade * CONFIG.TAG_MAX_OPACITY).toFixed(3);
      t.el.style.transform = 'translate3d(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px,0) translate(-50%, 0)';
    }
  }

  // ---------------------------------------------------------------------------
  // Home view
  // ---------------------------------------------------------------------------
  const home = (function () {
    const h = DATA.home || {};
    const byKey = h.key && objectsData.find(function (o) { return o.key === h.key; });
    if (byKey) return { ra: byKey.ra, dec: byKey.dec };
    if (h.ra != null && h.dec != null) return { ra: h.ra, dec: h.dec };
    return { ra: CONFIG.HOME.RA, dec: CONFIG.HOME.DEC };
  })();
  const maxPitch = CONFIG.MAX_PITCH_DEG * DEG;
  const homeYaw = yawForRA(home.ra);
  const homePitch = clamp(home.dec * DEG, -maxPitch, maxPitch);

  // ---------------------------------------------------------------------------
  // Cursor control
  // The cursor maps to an angle relative to an "anchor": target = anchor - cursor * range.
  // Whenever control is handed back (after returning home), the anchor is reset
  // so the current view stays put and the cursor carries on from there - no jumps.
  // ---------------------------------------------------------------------------
  let nx = 0, ny = 0;                  // cursor, -1..+1 (y down)
  let viewYaw = homeYaw, viewPitch = homePitch;
  let anchorYaw = homeYaw, anchorPitch = homePitch;
  let fov = CONFIG.FOV_DEG, fovTarget = CONFIG.FOV_DEG;
  let homing = true;                   // start at home; the first input takes over smoothly
  let lastInput = performance.now();

  function sensitivity() { return fov / CONFIG.FOV_DEG; } // finer control when zoomed in

  function takeControl() {
    if (!homing) return;
    homing = false;
    const s = sensitivity();
    anchorYaw = viewYaw + nx * CONFIG.YAW_RANGE_RAD * s;
    anchorPitch = viewPitch + ny * CONFIG.PITCH_RANGE_RAD * s;
  }

  function setCursor(e) {
    nx = clamp((e.clientX / window.innerWidth - 0.5) * 2, -1, 1);
    ny = clamp((e.clientY / window.innerHeight - 0.5) * 2, -1, 1);
  }

  window.addEventListener('mousemove', function (e) {
    setCursor(e);
    takeControl();
    lastInput = performance.now();
  }, { passive: true });

  window.addEventListener('wheel', function (e) {
    setCursor(e);
    takeControl();
    const delta = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;   // lines -> px
    fovTarget = clamp(fovTarget * Math.exp(delta * CONFIG.ZOOM_WHEEL_SPEED), CONFIG.ZOOM_MIN_FOV_DEG, CONFIG.FOV_DEG);
    lastInput = performance.now();
  }, { passive: true });

  window.addEventListener('dblclick', function (e) {
    setCursor(e);
    takeControl();
    fovTarget = fovTarget < CONFIG.FOV_DEG * 0.9 ? CONFIG.FOV_DEG : CONFIG.ZOOM_DOUBLE_CLICK_FOV_DEG;
    lastInput = performance.now();
  });

  // Change the field of view while keeping the sky point under the cursor fixed
  // on screen (zoom towards the cursor) and the cursor-to-angle mapping continuous.
  function applyZoom(newFov) {
    const s0 = fov / CONFIG.FOV_DEG, s1 = newFov / CONFIG.FOV_DEG;
    if (!homing) {
      // keep target = anchor - cursor * range * sensitivity unchanged
      anchorYaw += nx * CONFIG.YAW_RANGE_RAD * (s1 - s0);
      anchorPitch += ny * CONFIG.PITCH_RANGE_RAD * (s1 - s0);
      // rotate so the point under the cursor stays under the cursor
      const tv0 = Math.tan(fov * DEG / 2), tv1 = Math.tan(newFov * DEG / 2);
      const cx = nx, cy = -ny;
      const dYaw = Math.atan(cx * tv0 * camera.aspect) - Math.atan(cx * tv1 * camera.aspect);
      const dPitch = Math.atan(cy * tv0) - Math.atan(cy * tv1);
      anchorYaw -= dYaw; viewYaw -= dYaw;
      anchorPitch += dPitch; viewPitch = clamp(viewPitch + dPitch, -maxPitch, maxPitch);
    }
    fov = newFov;
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }

  // ---------------------------------------------------------------------------
  // Main loop (paused while the page is hidden)
  // ---------------------------------------------------------------------------
  let running = false;
  let lastTime = 0;
  const startTime = performance.now();

  function ease(rate, dt) { return 1 - Math.pow(1 - rate, dt * 60); } // frame-rate independent

  function update(now, dt) {
    if (!homing && (now - lastInput) / 1000 > CONFIG.IDLE_SECONDS) {
      homing = true;
      fovTarget = CONFIG.FOV_DEG;
    }

    // Zoom
    if (Math.abs(fovTarget - fov) > 1e-4) {
      applyZoom(fov + (fovTarget - fov) * ease(homing ? CONFIG.HOME_EASE : CONFIG.ZOOM_EASE, dt));
    }

    // Where to look
    let targetYaw, targetPitch, k;
    if (homing) {
      targetYaw = homeYaw + TAU * Math.round((viewYaw - homeYaw) / TAU); // nearest way round
      targetPitch = homePitch;
      k = ease(CONFIG.HOME_EASE, dt);
    } else {
      const s = sensitivity();
      targetYaw = anchorYaw - nx * CONFIG.YAW_RANGE_RAD * s;
      targetPitch = clamp(anchorPitch - ny * CONFIG.PITCH_RANGE_RAD * s, -maxPitch, maxPitch);
      k = ease(CONFIG.EASE, dt);
    }
    viewYaw += (targetYaw - viewYaw) * k;
    viewPitch += (targetPitch - viewPitch) * k;
    camera.rotation.set(viewPitch, viewYaw, 0);

    // Fade overlays in once their textures arrive
    const kf = 1 - Math.exp(-dt / (CONFIG.OVERLAY_FADE_SECONDS / 3));
    for (let i = 0; i < overlays.length; i++) {
      const o = overlays[i];
      if (o.loaded && ready && o.fade < 1) {
        o.fade = Math.min(1, o.fade + (1 - o.fade) * kf + 1e-3);
        o.mesh.material.uniforms.uOpacity.value = o.fade;
      }
    }

    if (twinkle) twinkle.material.uniforms.uTime.value = (now - startTime) / 1000;
    if (CONFIG.LABELS && labelObjects.length) updateLabel(dt);
    if (tags.length) updateTags(dt);
  }

  function frame(now) {
    if (document.hidden) { running = false; return; }
    const dt = Math.min((now - lastTime) / 1000, 0.1);       // clamp after stalls
    lastTime = now;
    update(now, dt);
    if (ready) renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }

  function start() {
    if (running || document.hidden) return;
    running = true;
    lastTime = performance.now();
    requestAnimationFrame(frame);
  }

  document.addEventListener('visibilitychange', start);
  start();

  // Small hook for debugging from the console, e.g. galaxySphere.lookAt(189.99, -11.62)
  window.galaxySphere = {
    CONFIG: CONFIG,
    camera: camera,
    scene: scene,
    raDecToVector: raDecToVector,
    lookAt: function (raDeg, decDeg, fovDeg) {
      homing = false;
      if (fovDeg) {                    // zoom about the screen centre, not the cursor
        fov = fovTarget = clamp(fovDeg, CONFIG.ZOOM_MIN_FOV_DEG, CONFIG.FOV_DEG);
        camera.fov = fov;
        camera.updateProjectionMatrix();
      }
      const s = sensitivity();
      anchorYaw = yawForRA(raDeg) + nx * CONFIG.YAW_RANGE_RAD * s;
      anchorPitch = decDeg * DEG + ny * CONFIG.PITCH_RANGE_RAD * s;
      lastInput = performance.now();
    },
    goHome: function () { lastInput = -1e9; },
    state: function () {
      return { yaw: viewYaw, pitch: viewPitch, fov: fov, homing: homing, overlays: overlays.length,
               loaded: overlays.filter(function (o) { return o.loaded; }).length };
    },
  };
})();
