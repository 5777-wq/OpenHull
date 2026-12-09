/* OpenHull local workbench (Stage 1).
 * Thin VIEW layer only: every naval number comes from the Python server API;
 * this file only renders and delegates user input (AGENTS.md §7).
 * Offline: all assets are served locally, zero external network requests. */
"use strict";

const $ = (id) => document.getElementById(id);
const LINE_COLORS = {
  stations: "#60a5fa",
  waterlines: "#34d399",
  buttocks: "#fbbf24",
  diagonals: "#c084fc",
};

const state = {
  hullId: "",
  snapshot: null,
  mesh: null,
  linesGroups: null,
  draft: null,
  trim: 0,
  heel: 0,
  waterMesh: null,
  waterFrame: null,
  waterTexture: null,
  waterBounds: null,
  waterBoundsKey: "",
  hullGroup: null,
  outerMeshes: [],
  innerMeshes: [],
  deckCapMesh: null,
  hullWire: null,
  lines3dGroup: null,
  highlight3dGroup: null,
  selectedCurve: null,
  compGroup: null,
  stageGrid: null,
  dockShadowPlane: null,
  showWireframe: false,
  showSurfaceLines: false,   // clean painted hull first; 型线 toggle on demand
  xrayHull: false,
  showFairness: false,
  showCurvatureComb: false,
  combDoc: null,
  combGroup: null,
  combKey: "",
  combCtrl: null,
  showSubdivCage: true,
  subdivNet: null,
  fairnessMeshes: [],
  subdivCageGroup: null,
  subdivNodeMeshes: [],
  selectedSubdivVert: 0,
  pointerTool: "orbit", // "orbit" | "pan"
  hydroCtrl: null,
  trimCtrl: null,
  heelCtrl: null,
  linesCtrl: null,
  stabilityCtrl: null,
  stabilityDoc: null,
  kgM: null,
  draftTimer: null,
  trimTimer: null,
  heelTimer: null,
  kgTimer: null,
  teachingPack: null,
  curriculumDone: new Set(),
  activeMission: "dimensions",
  modelId: "",        // A轮: multi-patch IGES direct view
  modelGroup: null,
  unfoldCtrl: null,
  unfoldDoc: null,
};

/* A轮 patch palette: one hue per patch image so the multi-patch
 * assembly reads at a glance (JBC = 45 patches -> 45 hues). */
function patchColor(i) {
  const hue = (i * 47) % 360;
  return new THREE.Color().setHSL(hue / 360, 0.52, 0.60);
}

/* 2D Lines independent per-view interactive camera state */
const linesCam = {
  views: {
    body: { zoom: 1.0, panX: 0, panY: 0 },
    sheer: { zoom: 1.0, panX: 0, panY: 0 },
    half: { zoom: 1.0, panX: 0, panY: 0 },
  },
  drag: false,
  activeViewId: null,
  pointerId: null,
  lx: 0,
  ly: 0,
  downX: 0,
  downY: 0,
  hoverX: null,
  hoverY: null,
  boxes: [],
  layout: null,
};

/* ------------------------------------------------------------------ */
/* UI helpers                                                         */
function syncRangeTrack(el) {
  const min = Number(el.min || 0);
  const max = Number(el.max || 100);
  const val = Number(el.value || 0);
  const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
  el.style.setProperty("--pct", `${Math.max(0, Math.min(100, pct)).toFixed(2)}%`);
}

function fmtTrim(deg) {
  const v = Number(deg || 0);
  if (Math.abs(v) < 0.05) return "0.0°";
  return `${v > 0 ? "+" : ""}${v.toFixed(1)}°`;
}

function updateHudAttitude() {
  const hud = $("hudAttitude");
  if (!state.snapshot || state.draft == null) {
    hud.textContent = "";
    return;
  }
  hud.textContent = `吃水 ${state.draft.toFixed(2)} m · 纵倾 ${fmtTrim(state.trim)}`
    + (Math.abs(state.heel || 0) > 1e-9
      ? ` · 横倾 ${(state.heel > 0 ? "+" : "")}${state.heel.toFixed(1)}°`
      : "");
}

function renderVesselDims(snap) {
  const strip = $("vesselDims");
  if (!snap) {
    strip.innerHTML = "";
    return;
  }
  const items = [
    ["垂线间长", `${snap.lpp_m.toFixed(1)} m`],
    ["型宽", `${snap.beam_m.toFixed(1)} m`],
    ["设计吃水", `${snap.draft_m.toFixed(2)} m`],
  ];
  strip.innerHTML = items
    .map(([k, v]) => `<span class="dim-chip">${k} <b>${v}</b></span>`)
    .join("");
}

function setActiveCamBtn(name) {
  document.querySelectorAll(".view-btn[data-cam]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.cam === name);
  });
}

function setPointerTool(tool) {
  state.pointerTool = tool;
  document.querySelectorAll(".tool-btn[data-tool]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.tool === tool);
  });
  const canvas = $("glCanvas");
  if (canvas) canvas.style.cursor = tool === "pan" ? "move" : "grab";
}

/* ------------------------------------------------------------------ */
/* API helpers: §6 refusals surface verbatim with actionable recovery */
async function api(path, signal, hint) {
  const res = await fetch(path, signal ? { signal } : undefined);
  const doc = await res.json();
  if (!doc.ok) {
    const e = doc.error || {};
    let msg = `拒绝：${e.field || "?"} = ${e.value ?? "?"}\n` +
              `允许范围：${e.allowed || "?"}\n理由：${e.why || "?"}`;
    if (hint) msg += `\n操作提示：${hint}`;
    showError(msg);
    const err = new Error("api refusal");
    err.isRefusal = true;
    throw err;
  }
  clearError();
  return doc;
}

async function apiPost(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const doc = await res.json();
  if (!doc.ok) {
    const e = doc.error || {};
    const msg = `拒绝：${e.field || "?"} = ${e.value ?? "?"}\n` +
                `允许范围：${e.allowed || "?"}\n理由：${e.why || "?"}`;
    showError(msg);
    const err = new Error("api refusal");
    err.isRefusal = true;
    throw err;
  }
  clearError();
  return doc;
}

function showError(text) {
  const box = $("errorBox");
  box.textContent = text;
  box.hidden = false;
  const tt = $("trimTable");
  if (tt) tt.classList.add("is-stale");
}

function clearError() {
  $("errorBox").hidden = true;
  const tt = $("trimTable");
  if (tt) tt.classList.remove("is-stale");
}

/* ------------------------------------------------------------------ */
/* 3D viewport (Three.js, ship coordinate frame: x fwd, y STARBOARD, z up).
   The transverse sign matches the backend's declared frame (b2.py:38-40:
   STARBOARD, TCG positive to starboard, heel positive = starboard DOWN).
   The previous header said "y port", which contradicted the backend and
   is what let the heel rotation land backwards. */
let renderer3d, scene3d, camera3d, keyLight3d, fillLight3d, rimLight3d;
const orbitTarget = { yaw: -0.78, pitch: 0.28, dist: 100, cx: 0, cy: 0, cz: 0 };
const orbitCur = { yaw: -0.78, pitch: 0.28, dist: 100, cx: 0, cy: 0, cz: 0 };
const orbitHome = { cx: 0, cy: 0, cz: 0, dist: 100 };
const dragState = { active: false, mode: null, pointerId: null, lx: 0, ly: 0, downX: 0, downY: 0 };

const CAM_PRESETS = {
  iso: { yaw: -0.78, pitch: 0.28 },
  profile: { yaw: -Math.PI / 2, pitch: 0.03 },
  body: { yaw: 0.0, pitch: 0.04 },
  plan: { yaw: -Math.PI / 2, pitch: 1.52 },
};

// The studio environment.  This is where a hull's FORM comes from.
//
// A ship's topsides are a large, almost flat surface: every point on the
// side shell shares nearly the same normal, so diffuse lights contribute a
// single CONSTANT there and the surface has nothing to model itself with.
// What does model it is the environment map: as the view slides along the
// hull the reflection vector sweeps across the environment, and an
// environment whose luminance changes smoothly with elevation paints a
// smooth ramp.  Discrete softbox panels (the first two attempts) give
// PLATEAUS instead - measured on the shipped build, the midship section
// read as a flat 110/255 slab with one hard 234/255 specular hairline, the
// classic "plastic" look.
//
// So: one continuous sky-to-water gradient on a dome, plus a single broad
// overhead panel to place the specular.  Measured after the switch (beam
// view, frozen camera, exact hull mask): median 198 -> 141, pixels above
// 220 (blown) 34.5% -> 0%, p10..p90 spread 41 -> 91, flat cells 56% -> 43%.
function buildStudioEnv(renderer) {
  try {
    const pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0x0c0c0c);

    // 1) continuous vertical gradient, painted on the inside of a large
    //    sphere: zenith -> upper sky -> horizon -> waterline -> water.
    //    The five stops are what make the hull's gradient read as a
    //    section rather than a swatch.
    const gradCanvas = document.createElement("canvas");
    gradCanvas.width = 32;
    gradCanvas.height = 256;
    const gctx = gradCanvas.getContext("2d");
    const skyGrad = gctx.createLinearGradient(0, 0, 0, 256);
    skyGrad.addColorStop(0.0, "#dfe3e8");   // zenith: bright overcast
    skyGrad.addColorStop(0.34, "#9aa0a6");  // upper sky
    skyGrad.addColorStop(0.52, "#5e6266");  // horizon band
    skyGrad.addColorStop(0.62, "#3a3d40");  // waterline
    skyGrad.addColorStop(1.0, "#1c1e20");   // water / floor
    gctx.fillStyle = skyGrad;
    gctx.fillRect(0, 0, 32, 256);
    const skyTexture = new THREE.CanvasTexture(gradCanvas);
    const dome = new THREE.Mesh(
      new THREE.SphereGeometry(50, 32, 24),
      new THREE.MeshBasicMaterial({ map: skyTexture, side: THREE.BackSide })
    );
    envScene.add(dome);

    // 2) one broad overhead panel, slightly forward, so there is a
    //    defined specular direction instead of a featureless dome.
    //    Deliberately a single panel: a second or third adds plateaus.
    const keyPanel = new THREE.Mesh(
      new THREE.PlaneGeometry(40, 22),
      new THREE.MeshBasicMaterial({ color: 0xf2f2f2, side: THREE.DoubleSide })
    );
    keyPanel.position.set(0, 30, 10);
    keyPanel.lookAt(0, 0, 0);
    envScene.add(keyPanel);

    const rt = pmrem.fromScene(envScene, 0.03);
    pmrem.dispose();
    return rt.texture;
  } catch (_) {
    return null;
  }
}

// A procedural deck-plating texture for the flat deck cap.
//
// The deck is one flat plate with a single normal, so lighting cannot put
// any gradient on it - the plan view was a dead grey rectangle.  A seam
// grid is what a real weather-deck has anyway (plating butts and seams),
// and it gives the plan view texture the light can work with.  Deliberately
// low contrast (a few grey levels): the owner's rule is monochrome, and the
// seam should read as plating, not as a drawn grid.
function makeDeckPlateTexture(lppM) {
  try {
    const size = 512;
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const g = c.getContext("2d");
    g.fillStyle = "#ececec";
    g.fillRect(0, 0, size, size);
    // A deck plate is roughly 2-3 m: pick the repeat count so the seams land
    // near that regardless of hull length, then draw long and short seams.
    const cells = Math.max(8, Math.min(40, Math.round(lppM / 2.8)));
    const step = size / cells;
    g.strokeStyle = "rgba(150,150,150,0.9)";
    g.lineWidth = Math.max(1, step * 0.03);
    for (let i = 0; i <= cells; i++) {
      const p = i * step;
      g.beginPath(); g.moveTo(p, 0); g.lineTo(p, size); g.stroke();
      // staggered butt joints so it reads as plating, not graph paper
      g.beginPath();
      g.moveTo(0, p); g.lineTo(size, p);
      g.stroke();
    }
    // faint per-plate value jitter: subtle, keeps it from looking printed
    for (let i = 0; i < cells; i++) {
      for (let j = 0; j < cells; j++) {
        const v = 234 + ((i * 7 + j * 13) % 15) - 7;
        g.fillStyle = `rgba(${v},${v},${v},0.55)`;
        g.fillRect(i * step + 1, j * step + 1, step - 2, step - 2);
      }
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    const rep = Math.max(6, Math.round(lppM / 8));
    tex.repeat.set(rep, Math.max(2, Math.round(rep * 0.35)));
    return tex;
  } catch (_) {
    return null;
  }
}

function applyCamPreset(name) {
  const preset = CAM_PRESETS[name];
  if (!preset) return;
  orbitTarget.yaw = preset.yaw;
  orbitTarget.pitch = preset.pitch;
  orbitTarget.cx = orbitHome.cx;
  orbitTarget.cy = orbitHome.cy;
  orbitTarget.cz = orbitHome.cz;
  orbitTarget.dist = orbitHome.dist;
  setActiveCamBtn(name);
}

function init3d() {
  const canvas = $("glCanvas");
  renderer3d = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer3d.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer3d.toneMapping = THREE.ACESFilmicToneMapping;
  // Exposure, measured on the HULL (not the frame).  The previous value of
  // 2.05 was tuned against whole-frame statistics, where ~70 % of the
  // pixels are dark backdrop and water - so it drove the ship itself to a
  // median of 197/255 with 34 % of its pixels blown past 220 in beam view.
  // With the gradient dome above, the same hull measures a clean 128/255
  // median, 97-point spread and zero blown pixels at 1.15.  ACES still
  // gives the soft shoulder on the specular.
  renderer3d.toneMappingExposure = 1.15;
  renderer3d.shadowMap.enabled = true;
  renderer3d.shadowMap.type = THREE.PCFSoftShadowMap;

  scene3d = new THREE.Scene();
  // vertical gradient backdrop (dusk shipyard sky) instead of flat black
  const bgCanvas = document.createElement("canvas");
  bgCanvas.width = 2; bgCanvas.height = 512;
  const bgCtx = bgCanvas.getContext("2d");
  const bgGrad = bgCtx.createLinearGradient(0, 0, 0, 512);
  bgGrad.addColorStop(0.0, "#161616");
  bgGrad.addColorStop(0.42, "#0d0d0d");
  bgGrad.addColorStop(0.72, "#080808");
  bgGrad.addColorStop(1.0, "#050505");
  bgCtx.fillStyle = bgGrad; bgCtx.fillRect(0, 0, 2, 512);
  scene3d.background = new THREE.CanvasTexture(bgCanvas);
  const envTex = buildStudioEnv(renderer3d);
  if (envTex) scene3d.environment = envTex;

  camera3d = new THREE.PerspectiveCamera(42, 1, 0.5, 30000);
  camera3d.up = new THREE.Vector3(0, 0, 1);

  // Ambient dome: the GROUND colour lights every downward-facing surface,
  // and a hull's bilge and bottom face down.  0x6e6e6e is the value that
  // measured best once the gradient dome carried the modelling: the hull
  // came out p5=56 / p50=125 / p95=203 (spread 139, zero blown pixels).
  // Brightening the ground to 0x808080 lifts the shadow ends but flattens
  // the whole hull to a spread of 87 - it buys no extra detail, it only
  // washes the form out.  Left where the measurement put it.
  scene3d.add(new THREE.HemisphereLight(0xf2f2f2, 0x6e6e6e, 0.85));

  // Key: a soft, slightly raking main light.  Lower than the first cut
  // (1.12) so the softbox environment does more of the modelling.
  keyLight3d = new THREE.DirectionalLight(0xf4f4f4, 0.85);
  keyLight3d.position.set(220, -240, 180);
  keyLight3d.castShadow = true;
  keyLight3d.shadow.mapSize.set(2048, 2048);
  keyLight3d.shadow.bias = -0.0003;
  scene3d.add(keyLight3d);
  scene3d.add(keyLight3d.target);

  // Fill and rim raised: the shadow side must stay readable, and the
  // rim is what separates the hull from the dark backdrop.
  fillLight3d = new THREE.DirectionalLight(0xc4c4c4, 0.55);
  fillLight3d.position.set(-220, 260, 140);
  scene3d.add(fillLight3d);

  rimLight3d = new THREE.DirectionalLight(0xb0b0b0, 0.80);
  rimLight3d.position.set(-160, 320, -60);
  scene3d.add(rimLight3d);

  const resize = () => {
    const w = Math.max(1, canvas.clientWidth);
    const h = Math.max(1, canvas.clientHeight);
    renderer3d.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer3d.setSize(w, h, false);
    camera3d.aspect = w / h;
    camera3d.updateProjectionMatrix();
  };
  window.addEventListener("resize", resize);
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(resize).observe(canvas.parentElement);
  }
  resize();

  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button === 1 || e.button === 2 || e.shiftKey || e.altKey || state.pointerTool === "pan") {
      dragState.mode = "pan";
    } else if (e.button === 0) {
      dragState.mode = "orbit";
    } else {
      return;
    }
    dragState.active = true;
    dragState.pointerId = e.pointerId;
    dragState.lx = e.clientX;
    dragState.ly = e.clientY;
    dragState.downX = e.clientX;
    dragState.downY = e.clientY;
    try {
      canvas.setPointerCapture(e.pointerId);
    } catch (_) {
      // ignore if capture is unsupported
    }
    canvas.style.cursor = "grabbing";
  });

  const endDrag = (e) => {
    if (!dragState.active) return;
    if (dragState.pointerId !== null && e && e.pointerId !== undefined && e.pointerId !== dragState.pointerId) {
      return;
    }
    const wasLeftClick =
      e &&
      e.type === "pointerup" &&
      e.button === 0 &&
      Math.hypot(e.clientX - dragState.downX, e.clientY - dragState.downY) < 5;
    dragState.active = false;
    dragState.mode = null;
    dragState.pointerId = null;
    canvas.style.cursor = state.pointerTool === "pan" ? "move" : "grab";
    if (wasLeftClick && state.hullId && !state.modelId) {
      pickHull3dCurve(e);
    }
  };

  window.addEventListener("pointerup", endDrag);
  window.addEventListener("pointercancel", endDrag);

  window.addEventListener("pointermove", (e) => {
    if (!dragState.active) return;
    if (dragState.pointerId !== null && e.pointerId !== dragState.pointerId) return;
    const dx = e.clientX - dragState.lx;
    const dy = e.clientY - dragState.ly;
    if (dx === 0 && dy === 0) return;
    dragState.lx = e.clientX;
    dragState.ly = e.clientY;
    setActiveCamBtn("");

    if (dragState.mode === "orbit") {
      orbitTarget.yaw -= dx * 0.0075;
      orbitTarget.pitch = Math.max(-1.45, Math.min(1.54, orbitTarget.pitch + dy * 0.0065));
    } else if (dragState.mode === "pan") {
      // Read true camera screen basis directly so pan never breaks at top-down pitch
      camera3d.updateMatrixWorld();
      const right = new THREE.Vector3().setFromMatrixColumn(camera3d.matrixWorld, 0).normalize();
      const up = new THREE.Vector3().setFromMatrixColumn(camera3d.matrixWorld, 1).normalize();
      const panScale = orbitCur.dist * 0.0016;
      orbitTarget.cx += (-right.x * dx + up.x * dy) * panScale;
      orbitTarget.cy += (-right.y * dx + up.y * dy) * panScale;
      orbitTarget.cz += (-right.z * dx + up.z * dy) * panScale;
    }
  });

  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const step = e.deltaMode === 1 ? e.deltaY * 28 : e.deltaY;
      const minD = Math.max(2, orbitHome.dist * 0.03);
      const maxD = Math.max(2000, orbitHome.dist * 6);
      orbitTarget.dist = Math.max(minD, Math.min(maxD, orbitTarget.dist * Math.exp(step * 0.0016)));
    },
    { passive: false }
  );

  canvas.addEventListener("dblclick", () => applyCamPreset("iso"));

  const lerp = (a, b, t) => a + (b - a) * t;
  const tick = () => {
    requestAnimationFrame(tick);
    const k = 0.28;
    orbitCur.yaw = lerp(orbitCur.yaw, orbitTarget.yaw, k);
    orbitCur.pitch = lerp(orbitCur.pitch, orbitTarget.pitch, k);
    orbitCur.dist = lerp(orbitCur.dist, orbitTarget.dist, k);
    orbitCur.cx = lerp(orbitCur.cx, orbitTarget.cx, k);
    orbitCur.cy = lerp(orbitCur.cy, orbitTarget.cy, k);
    orbitCur.cz = lerp(orbitCur.cz, orbitTarget.cz, k);

    const r = Math.max(orbitCur.dist, 1);
    camera3d.position.set(
      orbitCur.cx + r * Math.cos(orbitCur.pitch) * Math.cos(orbitCur.yaw),
      orbitCur.cy + r * Math.cos(orbitCur.pitch) * Math.sin(orbitCur.yaw),
      orbitCur.cz + r * Math.sin(orbitCur.pitch)
    );
    camera3d.lookAt(orbitCur.cx, orbitCur.cy, orbitCur.cz);
    renderer3d.render(scene3d, camera3d);
  };
  tick();
}

function disposeObject(obj) {
  if (!obj) return;
  scene3d.remove(obj);
  if (obj.traverse) {
    obj.traverse((child) => {
      if (child.geometry) child.geometry.dispose();
      if (child.material) {
        if (Array.isArray(child.material)) child.material.forEach((m) => m.dispose());
        else child.material.dispose();
      }
    });
  }
}

function buildSubGeom(posAttr, faceList, flipWinding) {
  const idx = [];
  for (let i = 0; i < faceList.length; i++) {
    const f = faceList[i];
    if (flipWinding) idx.push(f[0], f[2], f[1]);
    else idx.push(f[0], f[1], f[2]);
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", posAttr);
  geom.setIndex(idx);
  geom.computeVertexNormals();
  return geom;
}

function updateHullSurfaceStyle() {
  const fairnessMode = Boolean(state.showFairness && state.fairnessMeshes.length);
  for (const m of state.outerMeshes) {
    m.visible = !fairnessMode;
    const mat = m.material;
    if (state.xrayHull) {
      mat.transparent = true;
      mat.opacity = 0.24;
      mat.depthWrite = false;
    } else {
      mat.transparent = false;
      mat.opacity = 1.0;
      mat.depthWrite = true;
    }
    mat.needsUpdate = true;
  }
  for (const fm of state.fairnessMeshes) {
    fm.visible = fairnessMode;
  }
  for (const m of state.innerMeshes) {
    m.visible = !state.xrayHull && !fairnessMode;
  }
  if (state.deckCapMesh) {
    // the deck stays closed (owner verdict: the toggle earned nothing);
    // x-ray still dims it so the inside stays readable
    const dmat = state.deckCapMesh.material;
    dmat.transparent = state.xrayHull;
    dmat.opacity = state.xrayHull ? 0.16 : 1.0;
    dmat.depthWrite = !state.xrayHull;
    dmat.needsUpdate = true;
  }
  if (state.subdivCageGroup) {
    state.subdivCageGroup.visible = Boolean(state.showSubdivCage);
  }
}

function showHull(meshDoc, snapshot) {
  disposeObject(state.hullGroup);
  disposeObject(state.hullWire);
  disposeObject(state.stageGrid);
  disposeObject(state.dockShadowPlane);
  disposeObject(state.compGroup);
  state.compGroup = null;
  disposeObject(state.lines3dGroup);
  disposeObject(state.highlight3dGroup);
  state.hullGroup = null;
  state.outerMeshes = [];
  state.innerMeshes = [];
  state.fairnessMeshes = [];
  state.subdivCageGroup = null;
  state.subdivNodeMeshes = [];
  state.deckCapMesh = null;
  state.dockShadowPlane = null;
  state.lines3dGroup = null;
  state.highlight3dGroup = null;
  state.selectedCurve = null;
  updateLinkedCurveBar();
  state.waterBounds = null;
  state.waterBoundsKey = "";

  const { vertices, faces, face_groups: fg } = meshDoc;
  const posAttr = new THREE.Float32BufferAttribute(vertices.flatMap((v) => v), 3);
  state.paintWaterZ = snapshot.draft_m;   // the paint line starts at the
                                          // design waterline

  // Split shell (smooth curved surface) vs closures (sharp planar transom/stem/keel)
  // vs optional deck cap so 90 deg edges never smear shading across faces
  const shellFaces = [];
  const closureFaces = [];
  const deckFaces = [];
  if (fg && (fg.skin || fg.mirror)) {
    const pushRange = (dst, rng) => {
      if (!rng) return;
      for (let i = rng[0]; i < rng[1]; i++) dst.push(faces[i]);
    };
    pushRange(shellFaces, fg.skin);
    pushRange(shellFaces, fg.mirror);
    pushRange(closureFaces, fg.transom);
    pushRange(closureFaces, fg.stem);
    pushRange(closureFaces, fg.baseline);
    pushRange(deckFaces, fg.deck);
  } else {
    for (const f of faces) shellFaces.push(f);
  }

  const hullGroup = new THREE.Group();

  // Classic naval two-tone paint split EXACTLY at the live waterline:
  // the shader swaps to the antifouling colour below uWaterZ, so the
  // paint line follows the draft slider (and the tilted waterplane).
  const PAINT_ABOVE = 0xc8c8c8;   // neutral steel topsides
  const PAINT_BELOW = 0x8a4038;   // antifouling red below the waterline
  const applyWaterlinePaint = (mat, tag) => {
    mat.onBeforeCompile = (shader) => {
      shader.uniforms.uWaterZ = { value: state.paintWaterZ ?? 0 };
      shader.uniforms.uBelowColor = { value: new THREE.Color(PAINT_BELOW) };
      mat.userData.paintShader = shader;
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>",
                 "#include <common>\nvarying vec3 vWPos;")
        .replace("#include <begin_vertex>",
                 "#include <begin_vertex>\nvWPos = (modelMatrix * vec4(transformed, 1.0)).xyz;");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>",
                 "#include <common>\nvarying vec3 vWPos;\nuniform float uWaterZ;\nuniform vec3 uBelowColor;")
        .replace("vec4 diffuseColor = vec4( diffuse, opacity );",
                 "vec4 diffuseColor = vec4( diffuse, opacity );\n"
                 + "float below = step(vWPos.z, uWaterZ);\n"
                 + "diffuseColor.rgb = mix(diffuseColor.rgb, uBelowColor, below);");
    };
    // one program per material: three.js keys the cache on this string,
    // and sharing would skip the later materials' onBeforeCompile hooks
    mat.customProgramCacheKey = () => "waterline-paint-" + tag;
  };
  state.paintedMats = [];

  // A painted steel hull is NOT bare metal: low metalness keeps the
  // environment gradient readable instead of collapsing it into one mirror
  // ribbon.  The clearcoat is deliberately weak and rough (0.08 / 0.50):
  // the earlier 0.34 / 0.26 sharp coat put a 234/255 hairline down an
  // otherwise flat 110/255 topside, which is the "plastic" signature the
  // owner objected to.  Measured with the flat coat: no blown pixels, and
  // the flat share of the side shell drops by 13 points.
  const outerMat = new THREE.MeshPhysicalMaterial({
    color: PAINT_ABOVE,
    metalness: 0.0,
    roughness: 0.58,
    clearcoat: 0.08,
    clearcoatRoughness: 0.50,
    envMapIntensity: 1.0,
    side: THREE.FrontSide,
    polygonOffset: true,
    polygonOffsetFactor: 2,
    polygonOffsetUnits: 2,
  });
  applyWaterlinePaint(outerMat, "outer");
  state.paintedMats.push(outerMat);

  const innerMat = new THREE.MeshStandardMaterial({
    color: 0x4a4a4a,
    metalness: 0.08,
    roughness: 0.78,
    envMapIntensity: 0.35,
    side: THREE.FrontSide,
    polygonOffset: true,
    polygonOffsetFactor: 2,
    polygonOffsetUnits: 2,
  });
  applyWaterlinePaint(innerMat, "inner");
  state.paintedMats.push(innerMat);

  const closureMat = new THREE.MeshStandardMaterial({
    color: PAINT_ABOVE,
    metalness: 0.20,
    roughness: 0.52,
    envMapIntensity: 0.75,
    side: THREE.FrontSide,
    polygonOffset: true,
    polygonOffsetFactor: 2,
    polygonOffsetUnits: 2,
  });
  applyWaterlinePaint(closureMat, "closure");
  state.paintedMats.push(closureMat);

  const shellOutGeom = buildSubGeom(posAttr, shellFaces, false);
  const shellOutMesh = new THREE.Mesh(shellOutGeom, outerMat);
  shellOutMesh.castShadow = true;
  shellOutMesh.receiveShadow = true;
  hullGroup.add(shellOutMesh);
  state.outerMeshes.push(shellOutMesh);

  const shellInGeom = buildSubGeom(posAttr, shellFaces, true);
  const shellInMesh = new THREE.Mesh(shellInGeom, innerMat);
  shellInMesh.castShadow = true;
  shellInMesh.receiveShadow = true;
  hullGroup.add(shellInMesh);
  state.innerMeshes.push(shellInMesh);

  if (closureFaces.length) {
    const closeOutGeom = buildSubGeom(posAttr, closureFaces, false);
    const closeOutMesh = new THREE.Mesh(closeOutGeom, closureMat);
    closeOutMesh.castShadow = true;
    closeOutMesh.receiveShadow = true;
    hullGroup.add(closeOutMesh);
    state.outerMeshes.push(closeOutMesh);

    const closeInGeom = buildSubGeom(posAttr, closureFaces, true);
    const closeInMesh = new THREE.Mesh(closeInGeom, innerMat);
    closeInMesh.castShadow = true;
    closeInMesh.receiveShadow = true;
    hullGroup.add(closeInMesh);
    state.innerMeshes.push(closeInMesh);
  }

  if (deckFaces.length) {
    const deckGeom = buildSubGeom(posAttr, deckFaces, false);
    // The deck cap is a FLAT PLATE: every point shares one normal, so no
    // amount of lighting can model it and the plan view reads as a dead
    // grey rectangle (measured: a 6-point p10..p90 spread).  Lighting is
    // not the lever here - the surface needs its own detail.  A procedural
    // seam grid (a dark deck-plating line every few metres) gives the plan
    // view something to read and says "this is a deck" without departing
    // from the monochrome rule.
    const deckTex = makeDeckPlateTexture(snapshot.lpp_m || 100);
    // Value: 0x1d1d1d was a dead black plate (plan median 50/255) and
    // 0x3a3a3a over-lifted it (it dragged the iso view's shadow end up
    // with it, spread 139 -> 86).  0x242424 holds the iso spread at 120
    // while staying clearly darker than the topsides.  The map MULTIPLIES
    // into this colour, so the seam texture is drawn bright (see
    // makeDeckPlateTexture) and carries only a few grey levels of
    // difference.
    const deckMat = new THREE.MeshStandardMaterial({
      color: 0x303030,
      map: deckTex || null,
      metalness: 0.14,
      roughness: 0.82,
      envMapIntensity: 0.45,
      side: THREE.DoubleSide,
    });
    const deckMesh = new THREE.Mesh(deckGeom, deckMat);
    deckMesh.castShadow = true;
    deckMesh.receiveShadow = true;
    hullGroup.add(deckMesh);
    state.deckCapMesh = deckMesh;
  }

  // Crisp silhouette rim along open gunwale sheer, transom and keel seams
  const creaseGeom = new THREE.EdgesGeometry(shellOutGeom, 32);
  const creaseLines = new THREE.LineSegments(
    creaseGeom,
    new THREE.LineBasicMaterial({ color: 0xc0c0c0, transparent: true, opacity: 0.26 })
  );
  hullGroup.add(creaseLines);

  if (Array.isArray(meshDoc.fairness) && meshDoc.fairness.length === vertices.length) {
    const nVerts = vertices.length;
    const cols = new Float32Array(nVerts * 3);
    const cTmp = new THREE.Color();
    for (let vi = 0; vi < nVerts; vi++) {
      const kVal = Math.min(1.0, Math.abs(Number(meshDoc.fairness[vi] || 0)) / 0.28);
      if (kVal < 0.35) {
        cTmp.setHex(0x6ea8fe).lerp(new THREE.Color(0x34d399), kVal / 0.35);
      } else if (kVal < 0.72) {
        cTmp.setHex(0x34d399).lerp(new THREE.Color(0xf59e0b), (kVal - 0.35) / 0.37);
      } else {
        cTmp.setHex(0xf59e0b).lerp(new THREE.Color(0xef4444), (kVal - 0.72) / 0.28);
      }
      cols[vi * 3] = cTmp.r;
      cols[vi * 3 + 1] = cTmp.g;
      cols[vi * 3 + 2] = cTmp.b;
    }
    const fGeom = new THREE.BufferGeometry();
    fGeom.setAttribute("position", posAttr);
    fGeom.setAttribute("color", new THREE.BufferAttribute(cols, 3));
    fGeom.setIndex(faces.flat());
    fGeom.computeVertexNormals();
    const fMesh = new THREE.Mesh(
      fGeom,
      new THREE.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.45,
        metalness: 0.06,
        side: THREE.DoubleSide,
      })
    );
    fMesh.visible = Boolean(state.showFairness);
    hullGroup.add(fMesh);
    state.fairnessMeshes.push(fMesh);
  }

  state.hullGroup = hullGroup;
  updateHullSurfaceStyle();
  scene3d.add(hullGroup);

  const wireGeom = new THREE.BufferGeometry();
  wireGeom.setAttribute("position", posAttr);
  wireGeom.setIndex(faces.flat());
  const wireMat = new THREE.MeshBasicMaterial({
    color: 0x9a9a9a,
    wireframe: true,
    transparent: true,
    opacity: 0.18,
    depthWrite: false,
  });
  state.hullWire = new THREE.Mesh(wireGeom, wireMat);
  state.hullWire.visible = state.showWireframe;
  scene3d.add(state.hullWire);

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (const [x, y, z] of vertices) {
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  const cz = (minZ + maxZ) / 2;
  const span = Math.max(maxX - minX, maxY - minY, 10);
  const floorZ = Math.min(0, minZ);

  // Fit directional raking shadow frustum cleanly around the active vessel
  if (keyLight3d) {
    const r = span * 0.72;
    keyLight3d.position.set(cx + span * 0.56, cy - span * 0.72, cz + span * 0.44);
    keyLight3d.target.position.set(cx, cy, cz);
    keyLight3d.target.updateMatrixWorld();
    keyLight3d.shadow.camera.left = -r;
    keyLight3d.shadow.camera.right = r;
    keyLight3d.shadow.camera.top = r;
    keyLight3d.shadow.camera.bottom = -r;
    keyLight3d.shadow.camera.near = span * 0.1;
    keyLight3d.shadow.camera.far = span * 3.5;
    keyLight3d.shadow.normalBias = Math.max(0.02, span * 0.0005);
    keyLight3d.shadow.camera.updateProjectionMatrix();
  }
  if (fillLight3d) fillLight3d.position.set(cx - span * 0.65, cy + span * 0.70, cz + span * 0.36);
  if (rimLight3d) rimLight3d.position.set(cx - span * 0.40, cy + span * 0.90, cz - span * 0.15);

  const grid = new THREE.GridHelper(span * 1.45, 24, 0x1e1e1e, 0x111111);
  grid.rotation.x = Math.PI / 2;
  grid.position.set(cx, 0, floorZ);
  grid.material.transparent = true;
  grid.material.opacity = 0.85;
  scene3d.add(grid);
  state.stageGrid = grid;

  const shadowFloor = new THREE.Mesh(
    new THREE.PlaneGeometry(span * 1.45, span * 1.45),
    new THREE.ShadowMaterial({ opacity: 0.48 })
  );
  shadowFloor.position.set(cx, 0, floorZ + 0.02);
  shadowFloor.receiveShadow = true;
  scene3d.add(shadowFloor);
  state.dockShadowPlane = shadowFloor;

  orbitHome.cx = cx;
  orbitHome.cy = cy;
  orbitHome.cz = cz;
  // Framing: the first cut sat at span*1.32, which on a 280 m hull put
  // the ship in a small patch of a wide canvas (measured: the hull's
  // gradient footprint covered under a third of the viewport width),
  // so the surface modelling was unreadable at this size.  Pull in.
  orbitHome.dist = span * 0.92;

  Object.assign(orbitTarget, {
    yaw: CAM_PRESETS.iso.yaw,
    pitch: CAM_PRESETS.iso.pitch,
    cx, cy, cz,
    dist: orbitHome.dist,
  });
  Object.assign(orbitCur, orbitTarget);
  setActiveCamBtn("iso");

  $("viewportTitle").textContent = `三维船体 · ${state.hullId}`;
  if (state.subdivNet) renderSubdivCage3d(state.subdivNet, span);
  showWater(snapshot.draft_m, state.trim, state.heel);
  drawCompartments();
}

/* ------------------------------------------------------------------ */
/* Stage 3.7: declared compartment boxes as translucent 3D solids     */
function disposeCompartments() {
  if (state.compGroup) {
    disposeObject(state.compGroup);
    state.compGroup = null;
  }
}

async function drawCompartments() {
  disposeCompartments();
  if (!state.hullId || state.modelId) return;
  let doc;
  try {
    doc = await api(`/api/hull/${encodeURIComponent(state.hullId)}/compartments`);
  } catch (err) {
    if (!err.isRefusal) throw err;
    return;
  }
  const boxes = doc.compartments || [];
  if (!boxes.length) return;
  const group = new THREE.Group();
  // grayscale by kind (the deck's monochrome rule): holds deepest,
  // tanks mid, peaks/voids lightest
  const kindShade = {
    hold: 0x3f3f3f, machinery: 0x4a4a4a, tank: 0x585858,
    peak: 0x666666, void: 0x767676,
  };
  // the workbench frame is three.x = ship x, three.y = ship y
  // (transverse), three.z = ship z (UP, the draft axis)
  for (const b of boxes) {
    const bb = b.bounds_m;
    const sx = bb.x1_m - bb.x0_m;
    const sz = bb.z1_m - bb.z0_m;
    const y0 = bb.y0_m;
    const y1 = bb.y1_m;
    const sy = y1 - y0;
    if (!(sx > 0 && sy > 0 && sz > 0)) continue;
    const shade = kindShade[b.kind] || 0x555555;
    // the declared band is the STARBOARD slice; draw the P+S pair the
    // capacity table lists as one entry (a full-beam box mirrors onto
    // itself at y0 = 0 and is drawn once)
    const bands = y0 <= 1e-9 ? [[y0, y1]] : [[y0, y1], [-y1, -y0]];
    for (const [lo, hi] of bands) {
      const geom = new THREE.BoxGeometry(sx, hi - lo, sz);
      const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({
        color: shade,
        transparent: true,
        opacity: 0.2,
        depthWrite: false,
      }));
      mesh.position.set(
        (bb.x0_m + bb.x1_m) / 2,
        (lo + hi) / 2,
        (bb.z0_m + bb.z1_m) / 2
      );
      mesh.userData.compartment = b.name;
      mesh.userData.kind = b.kind;
      group.add(mesh);
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geom),
        new THREE.LineBasicMaterial({
          color: 0xdcdcdc, transparent: true, opacity: 0.45,
          depthWrite: false,
        })
      );
      edges.position.copy(mesh.position);
      group.add(edges);
    }
  }
  state.compGroup = group;
  scene3d.add(group);
  applyHeel(state.heel);
}

function showLines3d(groups) {
  disposeObject(state.lines3dGroup);
  state.lines3dGroup = null;
  if (!groups) return;

  const group = new THREE.Group();
  const mats = {
    stations: new THREE.LineBasicMaterial({ color: 0x60a5fa, transparent: true, opacity: 0.78 }),
    waterlines: new THREE.LineBasicMaterial({ color: 0x34d399, transparent: true, opacity: 0.85 }),
    buttocks: new THREE.LineBasicMaterial({ color: 0xfbbf24, transparent: true, opacity: 0.76 }),
    diagonals: new THREE.LineBasicMaterial({ color: 0xc084fc, transparent: true, opacity: 0.68 }),
  };

  for (const kind of ["stations", "waterlines", "buttocks", "diagonals"]) {
    const mat = mats[kind];
    for (const curve of groups[kind] || []) {
      if (!curve.points || curve.points.length < 2) continue;
      const flat = [];
      for (const p of curve.points) {
        flat.push(p[0], p[1], p[2]);
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.Float32BufferAttribute(flat, 3));
      const line = curve.closed ? new THREE.LineLoop(geom, mat) : new THREE.Line(geom, mat);
      group.add(line);
    }
  }
  group.visible = state.showSurfaceLines;
  state.lines3dGroup = group;
  scene3d.add(group);
}

/* Design loop: curvature comb of one station.  The server cuts the
 * section from the editable cage when the hull has one, otherwise from
 * the validated offsets table, and returns points (y, z) plus the comb
 * segments.  Drawn in the body plan and on the station plane in 3D. */
function currentCombStation() {
  const sel = state.selectedCurve;
  if (sel && sel.kind === "stations") return Number(sel.value);
  return state.snapshot ? state.snapshot.lpp_m / 2 : null;
}

function disposeCurvatureComb() {
  if (state.combCtrl) {
    state.combCtrl.abort();
    state.combCtrl = null;
  }
  disposeObject(state.combGroup);
  state.combGroup = null;
  state.combDoc = null;
  state.combKey = "";
}

function showCurvatureComb3d(doc) {
  disposeObject(state.combGroup);
  state.combGroup = null;
  if (!doc || !Array.isArray(doc.points) || doc.points.length < 2) return;
  const x = Number(doc.station_m);
  const group = new THREE.Group();
  const pts = doc.points.map((p) => new THREE.Vector3(x, p[0], p[1]));
  const sectionLine = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({
      color: 0xf1f5f9, transparent: true, opacity: 0.95, depthTest: false,
    })
  );
  sectionLine.renderOrder = 12;
  group.add(sectionLine);
  const segPos = [];
  for (const seg of doc.comb || []) {
    segPos.push(x, seg[0][0], seg[0][1], x, seg[1][0], seg[1][1]);
  }
  if (segPos.length) {
    const combGeom = new THREE.BufferGeometry();
    combGeom.setAttribute("position", new THREE.Float32BufferAttribute(segPos, 3));
    const combLines = new THREE.LineSegments(
      combGeom,
      new THREE.LineBasicMaterial({
        color: 0x94a3b8, transparent: true, opacity: 0.72, depthTest: false,
      })
    );
    combLines.renderOrder = 13;
    group.add(combLines);
  }
  state.combGroup = group;
  scene3d.add(group);
  applyHeel(state.heel);
}

async function refreshCurvatureComb() {
  if (!state.showCurvatureComb) {
    disposeCurvatureComb();
    return;
  }
  if (!state.hullId || !state.snapshot) {
    disposeCurvatureComb();
    return;
  }
  const station = currentCombStation();
  if (station === null) return;
  const levels = state.subdivNet?.levels ?? 3;
  const key = `${state.hullId}|${Number(station).toFixed(3)}|${levels}`;
  if (key === state.combKey) return;
  if (state.combCtrl) state.combCtrl.abort();
  const ctrl = new AbortController();
  state.combCtrl = ctrl;
  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/curvature?station=${Number(station).toFixed(3)}&levels=${levels}`,
      ctrl.signal
    );
    if (!state.showCurvatureComb) return;
    state.combDoc = doc;
    state.combKey = key;
    showCurvatureComb3d(doc);
    if (state.linesGroups && state.snapshot) drawLines(state.linesGroups, state.snapshot);
  } catch (err) {
    if (err.name !== "AbortError" && !err.isRefusal) throw err;
  }
}

function getWaterTexture() {
  if (state.waterTexture) return state.waterTexture;
  // Radial falloff water: brighter near the hull, fading out to the dark
  // horizon, with a faint COOL CAST so the plane reads as water rather
  // than as another grey panel.  The cast is deliberately very slight -
  // the owner's UI verdict is monochrome, so this is a hint of cold
  // water, not a blue.
  const wTexCanvas = document.createElement("canvas");
  wTexCanvas.width = wTexCanvas.height = 512;
  const wCtx = wTexCanvas.getContext("2d");
  const wGrad = wCtx.createRadialGradient(256, 256, 30, 256, 256, 310);
  wGrad.addColorStop(0.0, "rgba(198,206,210,0.85)");
  wGrad.addColorStop(0.55, "rgba(128,140,146,0.70)");
  wGrad.addColorStop(1.0, "rgba(62,70,74,0.40)");
  wCtx.fillStyle = wGrad; wCtx.fillRect(0, 0, 512, 512);
  state.waterTexture = new THREE.CanvasTexture(wTexCanvas);
  return state.waterTexture;
}

function getMeshWaterBounds(mesh) {
  let lo = Infinity, hi = -Infinity, ylo = Infinity, yhi = -Infinity;
  for (const v of mesh.vertices) {
    if (v[0] < lo) lo = v[0];
    if (v[0] > hi) hi = v[0];
    if (v[1] < ylo) ylo = v[1];
    if (v[1] > yhi) yhi = v[1];
  }
  const w = Math.max((hi - lo) * 1.14, 10);
  const b = Math.max((yhi - ylo) * 2.1, w * 0.34);
  return { cx: (lo + hi) / 2, w, b };
}

function showWater(draftM, trimDeg, heelDeg) {
  if (!state.mesh) {
    disposeObject(state.waterMesh);
    disposeObject(state.waterFrame);
    state.waterMesh = null;
    state.waterFrame = null;
    return;
  }

  // the two-tone hull paint follows the LIVE waterline
  state.paintWaterZ = draftM;
  for (const m of state.paintedMats || []) {
    if (m.userData.paintShader) {
      m.userData.paintShader.uniforms.uWaterZ.value = draftM;
    }
  }

  const key = `${state.hullId}:${state.mesh.vertices.length}`;
  if (!state.waterBounds || state.waterBoundsKey !== key) {
    state.waterBounds = getMeshWaterBounds(state.mesh);
    state.waterBoundsKey = key;
    disposeObject(state.waterMesh);
    disposeObject(state.waterFrame);
    state.waterMesh = null;
    state.waterFrame = null;
  }
  const { cx, w, b } = state.waterBounds;

  if (!state.waterMesh) {
    const planeGeom = new THREE.PlaneGeometry(w, b);
    const plane = new THREE.Mesh(
      planeGeom,
      new THREE.MeshBasicMaterial({
        map: getWaterTexture(),
        transparent: true,
        opacity: 0.42,
        side: THREE.DoubleSide,
        depthWrite: false,
      })
    );
    plane.renderOrder = 4;

    const edgeGeom = new THREE.EdgesGeometry(planeGeom);
    const frame = new THREE.LineSegments(
      edgeGeom,
      new THREE.LineBasicMaterial({
        color: 0xd0d0d0,
        transparent: true,
        opacity: 0.5,
      })
    );
    state.waterMesh = plane;
    state.waterFrame = frame;
    scene3d.add(plane);
    scene3d.add(frame);
  }

  // Tilt the waterplane by trim ONLY (heel is carried by the HULL
  // rigid-body rotation, below): a real sea surface stays level, the
  // ship heels into it.  Ship frame: z-up, x fwd; the trim tilt gives
  // the plane the normal (-tan(trim), 0, 1).
  const tt = Math.tan(((trimDeg || 0) * Math.PI) / 180);
  const quat = new THREE.Quaternion().setFromUnitVectors(
    new THREE.Vector3(0, 0, 1),
    new THREE.Vector3(-tt, 0, 1).normalize()
  );
  state.waterMesh.quaternion.copy(quat);
  state.waterMesh.position.set(cx, 0, draftM);
  state.waterFrame.quaternion.copy(quat);
  state.waterFrame.position.set(cx, 0, draftM);

  // HEEL: the SEA stays level (above), the SHIP heels into it.  A
  // rigid-body rotation about the ship's longitudinal axis (three.x)
  // is exactly what a heeling ship does - the hull, its wireframe and
  // the compartment overlay all turn together.
  applyHeel(heelDeg);
}

function applyHeel(heelDeg) {
  const a = ((heelDeg || 0) * Math.PI) / 180;
  // SIGN, verified against the backend rather than assumed.
  //
  // The backend's declared frame (b2.py): +y is STARBOARD and a POSITIVE
  // heel puts the STARBOARD side DOWN (the waterline rises with +y:
  // z = T + y·tan(heel)).  Measured: at heel = +20 deg the attitude call
  // returns tcb_m = +1.98, i.e. the buoyant centre moves to +y - the side
  // that sank.
  //
  // three.js rotates about +x by a right-handed rule:
  //   y' =  y·cos a − z·sin a
  //   z' =  y·sin a + z·cos a
  // so a POSITIVE rotation.x LIFTS the +y side (measured in the live view:
  // the +y deck edge rose to z = 20.9 while the −y edge fell to 10.1).
  // That is the opposite of the backend, so the angle is NEGATED here.  The
  // previous version used `+a` and the ship visibly heeled the wrong way
  // while the TCB readout said otherwise.
  //
  // The surface 型线 (lines3dGroup) is a separate top-level group built in
  // its own ship frame, so it must turn with the hull or it hangs in the
  // upright position (found in the review).
  const aThree = -a;
  for (const obj of [state.hullGroup, state.hullWire, state.compGroup,
                     state.lines3dGroup, state.highlight3dGroup,
                     state.combGroup]) {
    if (!obj) continue;
    obj.rotation.x = aThree;
  }
}

/* ------------------------------------------------------------------ */
/* A轮: multi-patch IGES direct view + plate unfolding card           */
function disposeHullStage() {
  disposeObject(state.hullGroup);
  disposeObject(state.hullWire);
  disposeObject(state.stageGrid);
  disposeObject(state.dockShadowPlane);
  disposeObject(state.lines3dGroup);
  disposeObject(state.highlight3dGroup);
  disposeObject(state.waterMesh);
  disposeObject(state.waterFrame);
  disposeCurvatureComb();
  state.hullGroup = null;
  state.outerMeshes = [];
  state.innerMeshes = [];
  state.fairnessMeshes = [];
  state.subdivCageGroup = null;
  state.subdivNodeMeshes = [];
  state.deckCapMesh = null;
  state.hullWire = null;
  state.lines3dGroup = null;
  state.highlight3dGroup = null;
  state.selectedCurve = null;
  updateLinkedCurveBar();
  state.stageGrid = null;
  state.dockShadowPlane = null;
  state.waterBounds = null;
  state.waterBoundsKey = "";
  state.waterMesh = null;
  state.waterFrame = null;
}

function setHullPanelsVisible(visible) {
  // the draft/trim sliders, the unfold card and the 3D snapshot export
  // are all bound to the LEDGER hull; during multi-patch model view
  // they would silently act on the previous ship (review round)
  for (const id of ["hydroSection", "trimSection", "stabilitySection", "unfoldCard"]) {
    const el = document.getElementById(id);
    if (el) el.hidden = !visible;
  }
  const subSec = $("subdivSection");
  if (subSec) subSec.hidden = !visible || !state.subdivNet;
  const subBtn = $("subdivCageBtn");
  if (subBtn) subBtn.hidden = !visible || !state.subdivNet;
  $("snapshotBtn").hidden = !visible;
  const note = document.getElementById("modelNote");
  if (note) note.hidden = visible;
}

async function showModel(modelId) {
  const doc = await api(`/api/model/${encodeURIComponent(modelId)}`);
  state.modelId = modelId;
  disposeHullStage();
  disposeObject(state.modelGroup);
  state.modelGroup = null;
  setHullPanelsVisible(false);
  clearUnfoldCard();

  const { vertices, triangles, tri_patch: triPatch, patch_spans: spans,
          grid_shapes: shapes } = doc.mesh;
  const posAttr = new THREE.Float32BufferAttribute(vertices.flatMap((v) => v), 3);

  // group triangle indices per patch image -> one coloured mesh each
  const perImage = new Map();
  triangles.forEach((f, ti) => {
    const k = triPatch[ti];
    if (!perImage.has(k)) perImage.set(k, []);
    perImage.get(k).push(f);
  });
  const group = new THREE.Group();
  for (const [k, faces] of [...perImage.entries()].sort((a, b) => a[0] - b[0])) {
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", posAttr);
    geom.setIndex(faces.flat());
    geom.computeVertexNormals();
    const mesh = new THREE.Mesh(geom, new THREE.MeshStandardMaterial({
      color: patchColor(k),
      metalness: 0.18,
      roughness: 0.55,
      side: THREE.DoubleSide,   // as-modelled patch orientation varies
    }));
    group.add(mesh);
  }
  // patch boundary loops: the seam grid straight from grid_shapes
  const lineMat = new THREE.LineBasicMaterial({
    color: 0xeaf2fb, transparent: true, opacity: 0.38,
  });
  spans.forEach(([start], k) => {
    const [rows, cols] = shapes[k];
    const at = (r, c) => vertices[start + r * cols + c];
    const loop = [];
    for (let c = 0; c < cols; c++) loop.push(at(0, c));
    for (let r = 1; r < rows; r++) loop.push(at(r, cols - 1));
    for (let c = cols - 2; c >= 0; c--) loop.push(at(rows - 1, c));
    for (let r = rows - 2; r >= 1; r--) loop.push(at(r, 0));
    if (loop.length < 3) return;
    const geom = new THREE.BufferGeometry();
    geom.setAttribute("position", new THREE.Float32BufferAttribute(
      loop.flatMap((p) => p), 3));
    group.add(new THREE.LineLoop(geom, lineMat));
  });

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (const [x, y, z] of vertices) {
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = (minZ + maxZ) / 2;
  const span = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1);
  state.modelGroup = group;
  scene3d.add(group);
  orbitHome.cx = cx; orbitHome.cy = cy; orbitHome.cz = cz;
  orbitHome.dist = span * 1.5;
  Object.assign(orbitTarget, {
    yaw: CAM_PRESETS.iso.yaw, pitch: CAM_PRESETS.iso.pitch,
    cx, cy, cz, dist: orbitHome.dist,
  });
  Object.assign(orbitCur, orbitTarget);
  $("viewportTitle").textContent =
    `多片模型直视 · ${modelId}（${doc.patch_count} 片 · 模型自身单位）`;
  // the bottom-right pill shares the strip with the interaction hint:
  // keep it SHORT (the full units declaration rides in the modelNote
  // card - the review round caught the long English note spanning the
  // whole bottom edge and covering the hint)
  $("hudAttitude").textContent = "模型自身单位直视 · 原始模型不入台账";
  const unitNote = document.getElementById("modelUnitNote");
  if (unitNote) unitNote.textContent = doc.note;
}

function clearUnfoldCard() {
  state.unfoldDoc = null;
  const canvas = $("unfoldCanvas");
  if (canvas) {
    const ctx = canvas.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }
  $("unfoldTable").innerHTML = "";
  $("unfoldArea").textContent = "—";
}

async function refreshUnfold() {
  if (!state.hullId || !state.snapshot || state.modelId) return;
  if (state.unfoldCtrl) state.unfoldCtrl.abort();
  const ctrl = new AbortController();
  state.unfoldCtrl = ctrl;
  const x = $("unfoldX").value.trim();
  const z = $("unfoldZ").value.trim();
  if (!x || !z) return;
  const ruling = $("unfoldRuling").value;
  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/unfold?x=${encodeURIComponent(x)}&z=${encodeURIComponent(z)}&ruling=${ruling}`,
      ctrl.signal);
    state.unfoldDoc = doc;
    drawUnfold(doc);
    const rows = [
      ["板块窗口",
       `${doc.panel.x_used_m[0].toFixed(1)}–${doc.panel.x_used_m[1].toFixed(1)} m × ` +
       `${doc.panel.z_used_m[0].toFixed(1)}–${doc.panel.z_used_m[1].toFixed(1)} m`],
      ["三维面积", fmtCell(doc.area_3d_m2.toFixed(2), "m²")],
      ["平铺面积", fmtCell(doc.area_flat_m2.toFixed(2), "m²")],
      ["面积差", fmtCell((doc.area_rel_diff * 100).toFixed(4), "%")],
      ["对角残差", fmtCell(doc.max_diag_residual_m.toExponential(2), "m")],
    ];
    $("unfoldTable").innerHTML = rows
      .map((r) => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`)
      .join("");
    $("unfoldArea").textContent = `${doc.area_flat_m2.toFixed(1)} m²`;
  } catch (err) {
    if (err.isRefusal) {
      // a refused window must not leave the PREVIOUS panel's drawing
      // and numbers next to the red error (review round)
      clearUnfoldCard();
    }
    if (err.name !== "AbortError" && !err.isRefusal) throw err;
  }
}

function drawUnfold(doc) {
  const canvas = $("unfoldCanvas");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const cssW = Math.max(40, Math.round(rect.width) || 240);
  const cssH = Math.max(40, Math.round(rect.height) || 150);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(cssW * dpr);
  canvas.height = Math.round(cssH * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  const flat = doc.flat;                     // (N, M, 2)
  let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
  for (const row of flat) for (const [u, v] of row) {
    if (u < u0) u0 = u; if (u > u1) u1 = u;
    if (v < v0) v0 = v; if (v > v1) v1 = v;
  }
  const spanU = Math.max(u1 - u0, 1e-9);
  const spanV = Math.max(v1 - v0, 1e-9);
  const pad = 10;
  const scale = Math.min((cssW - pad * 2) / spanU, (cssH - pad * 2) / spanV);
  const ox = (cssW - spanU * scale) / 2;
  const oy = (cssH - spanV * scale) / 2;
  const px = (p) => ox + (p[0] - u0) * scale;
  const py = (p) => cssH - (oy + (p[1] - v0) * scale);  // canvas y down

  ctx.strokeStyle = "rgba(255, 255, 255, 0.28)";
  ctx.lineWidth = 0.8;
  for (let i = 0; i < flat.length; i++) {           // rulings (constant i)
    ctx.beginPath();
    for (let j = 0; j < flat[i].length; j++) {
      const p = flat[i][j];
      if (j === 0) ctx.moveTo(px(p), py(p));
      else ctx.lineTo(px(p), py(p));
    }
    ctx.stroke();
  }
  for (let j = 0; j < flat[0].length; j++) {        // butts (constant j)
    ctx.beginPath();
    for (let i = 0; i < flat.length; i++) {
      const p = flat[i][j];
      if (i === 0) ctx.moveTo(px(p), py(p));
      else ctx.lineTo(px(p), py(p));
    }
    ctx.stroke();
  }
  const outline = [];
  for (let j = 0; j < flat[0].length; j++) outline.push(flat[0][j]);
  for (let i = 1; i < flat.length; i++) outline.push(flat[i][flat[0].length - 1]);
  for (let j = flat[0].length - 2; j >= 0; j--) outline.push(flat[flat.length - 1][j]);
  for (let i = flat.length - 2; i >= 1; i--) outline.push(flat[i][0]);
  ctx.strokeStyle = "#f2f2f2";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  outline.forEach((p, k) => {
    if (k === 0) ctx.moveTo(px(p), py(p));
    else ctx.lineTo(px(p), py(p));
  });
  ctx.closePath();
  ctx.stroke();
}

/* ------------------------------------------------------------------ */
/* HiDPI 2D lines plan (Free!SHIP / naval engineering standard)       */
/* - Body Plan (left): aft-body left (-y), fore-body right (+y), CL   */
/* - Sheer Plan (top-right): vertical stations, waterlines, buttocks  */
/* - Half-Breadth Plan (bottom-right): TRUE half-breadth 0..+B/2 only */
function curveMeanY(curve) {
  let sum = 0;
  for (const p of curve.points) sum += p[1];
  return curve.points.length ? sum / curve.points.length : 0;
}

function strokePolyline(ctx, pts, sx, sy, fx, fy) {
  if (!pts || pts.length < 2) return;
  ctx.beginPath();
  for (let i = 0; i < pts.length; i++) {
    const px = sx(fx(pts[i]));
    const py = sy(fy(pts[i]));
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.stroke();
}

/* Extract only the positive-y (starboard half-breadth) contiguous spans of a loop,
 * interpolating exact y = 0 crossings so closed waterlines never chord across CL. */
function halfBreadthRuns(points, closed) {
  const n = points.length;
  if (n < 2) return [];
  const src = closed ? [...points, points[0]] : points;
  const runs = [];
  let cur = [];
  const eps = -0.02;

  for (let i = 0; i < src.length; i++) {
    const p = src[i];
    const inside = p[1] >= eps;
    if (i > 0) {
      const prev = src[i - 1];
      const prevInside = prev[1] >= eps;
      if (inside !== prevInside) {
        const denom = prev[1] - p[1];
        const t = Math.abs(denom) > 1e-12 ? prev[1] / denom : 0.5;
        const cross = [
          prev[0] + t * (p[0] - prev[0]),
          0.0,
          prev[2] + t * (p[2] - prev[2]),
        ];
        if (prevInside) {
          cur.push(cross);
          if (cur.length >= 2) runs.push(cur);
          cur = [];
        } else {
          cur = [cross];
        }
      }
    }
    if (inside) cur.push([p[0], Math.max(0, p[1]), p[2]]);
  }
  if (cur.length >= 2) runs.push(cur);
  return runs;
}

function drawLines(groups, snapshot) {
  const canvas = $("linesCanvas");
  if (!canvas || !groups || !snapshot) return;

  const rect = canvas.getBoundingClientRect();
  const cssW = rect.width > 40 ? Math.round(rect.width) : 1200;
  const cssH = rect.height > 40 ? Math.round(rect.height) : 360;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
  }

  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  const L = snapshot.lpp_m;
  const halfB = snapshot.beam_m / 2;
  const T = snapshot.draft_m;
  const margin = 10;
  const gap = 8;
  const leftW = Math.max(195, Math.min(280, Math.round(cssW * 0.25)));
  const rightW = Math.max(240, cssW - margin * 2 - gap - leftW);
  const topH = Math.round((cssH - margin * 2 - gap) * 0.45);
  const botH = cssH - margin * 2 - gap - topH;

  // Deduplicate plane positions cleanly for reference gridlines
  const stationXs = Array.from(new Set((groups.stations || []).map((c) => Number(c.value.toFixed(3))))).sort((a, b) => a - b);
  const wlZs = Array.from(new Set((groups.waterlines || []).map((c) => Number(c.value.toFixed(3))))).sort((a, b) => a - b);
  const buttYs = Array.from(new Set((groups.buttocks || []).map((c) => Number(c.value.toFixed(3))))).sort((a, b) => a - b);
  const diagZs = Array.from(new Set((groups.diagonals || []).map((c) => Number(c.value.toFixed(3))))).sort((a, b) => a - b);

  // Align Sheer & Half-Breadth horizontal x-axis while keeping strict 1:1 scale per view
  const views = [
    {
      id: "body",
      name: "横剖线 Body（左艉 / 右艏）",
      meta: `±${halfB.toFixed(1)} m`,
      box: { x: margin, y: margin, w: leftW, h: cssH - margin * 2 },
      xr: [-halfB, halfB],
      yr: [0, T],
    },
    {
      id: "sheer",
      name: "纵剖线 Sheer",
      meta: `Lpp ${L.toFixed(1)} m`,
      box: { x: margin + leftW + gap, y: margin, w: rightW, h: topH },
      xr: [0, L],
      yr: [0, T],
    },
    {
      id: "half",
      name: "半宽图 Half-Breadth（半船宽 0～B/2）",
      meta: `B/2 ${halfB.toFixed(1)} m`,
      box: { x: margin + leftW + gap, y: margin + topH + gap, w: rightW, h: botH },
      xr: [0, L],
      yr: [0, halfB],
    },
  ];

  // Shared x-scale between Sheer and Half-Breadth when constrained by length
  const padX = 14, padTop = 26, padBot = 12;
  const rIw = Math.max(20, rightW - padX * 2);
  const sheerScale = Math.min(rIw / L, Math.max(20, topH - padTop - padBot) / (T || 1));
  const halfScale = Math.min(rIw / L, Math.max(20, botH - padTop - padBot) / (halfB || 1));
  const sharedLongScale = Math.min(sheerScale, halfScale);

  linesCam.layout = { cssW, cssH, dpr, L, halfB, T };
  linesCam.boxes = [];

  views.forEach((view) => {
    const vc = linesCam.views[view.id];
    const { x: bx, y: by, w: bw, h: bh } = view.box;
    ctx.fillStyle = "#101010";
    ctx.fillRect(bx, by, bw, bh);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.07)";
    ctx.lineWidth = 1;
    ctx.strokeRect(bx + 0.5, by + 0.5, bw - 1, bh - 1);

    const iw = Math.max(20, bw - padX * 2);
    const ih = Math.max(20, bh - padTop - padBot);
    const [xlo, xhi] = view.xr;
    const [ylo, yhi] = view.yr;
    const spanX = xhi - xlo || 1;
    const spanY = yhi - ylo || 1;
    const baseScale = view.id === "body" ? Math.min(iw / spanX, ih / spanY) : sharedLongScale;
    const scale = baseScale * vc.zoom;

    const baseOx = bx + padX + (iw - spanX * baseScale) / 2;
    const baseOy = by + padTop + (ih + spanY * baseScale) / 2;
    const cxView = bx + bw / 2;
    const cyView = by + padTop + ih / 2;
    const sx = (vx) => cxView + (baseOx + (vx - xlo) * baseScale - cxView) * vc.zoom + vc.panX;
    const sy = (vy) => cyView + (baseOy - (vy - ylo) * baseScale - cyView) * vc.zoom + vc.panY;

    linesCam.boxes.push({ view, sx, sy, scale, bx, by, bw, bh, cxView, cyView });

    // Inner clipped architectural CAD canvas
    ctx.save();
    ctx.beginPath();
    ctx.rect(bx + 1, by + 22, bw - 2, bh - 23);
    ctx.clip();

    // Subtle CAD station/waterline/buttock plane gridlines
    ctx.lineWidth = 0.8;
    if (view.id === "body") {
      // Waterline & buttock reference grid + 45 deg diagonal rays
      ctx.strokeStyle = "rgba(52, 211, 153, 0.16)";
      wlZs.forEach((wz) => {
        ctx.beginPath();
        ctx.moveTo(sx(-halfB), sy(wz));
        ctx.lineTo(sx(halfB), sy(wz));
        ctx.stroke();
      });
      ctx.strokeStyle = "rgba(251, 191, 36, 0.14)";
      buttYs.forEach((byv) => {
        for (const sign of [-1, 1]) {
          ctx.beginPath();
          ctx.moveTo(sx(sign * byv), sy(0));
          ctx.lineTo(sx(sign * byv), sy(T));
          ctx.stroke();
        }
      });
      ctx.strokeStyle = "rgba(192, 132, 252, 0.22)";
      diagZs.forEach((dz) => {
        for (const sign of [-1, 1]) {
          ctx.beginPath();
          ctx.moveTo(sx(0), sy(dz));
          ctx.lineTo(sx(sign * halfB), sy(dz - halfB));
          ctx.stroke();
        }
      });

      // Centerline & Baseline
      ctx.strokeStyle = "rgba(255, 255, 255, 0.22)";
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(0) + 4);
      ctx.lineTo(sx(0), sy(T) - 6);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(sx(-halfB), sy(0));
      ctx.lineTo(sx(halfB), sy(0));
      ctx.stroke();

      // Aft stations on LEFT (-y), Fore stations on RIGHT (+y), Midship full
      const epsMid = L * 0.002;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      (groups.stations || []).forEach((curve) => {
        if (!curve.points || curve.points.length < 2) return;
        const meanY = curveMeanY(curve);
        const midDiff = curve.value - L / 2;
        if (midDiff < -epsMid && meanY > 0.05) return; // aft body -> left (-y) only
        if (midDiff > epsMid && meanY < -0.05) return; // fore body -> right (+y) only
        const isMid = Math.abs(midDiff) <= epsMid;
        ctx.strokeStyle = isMid ? "#e2e8f0" : LINE_COLORS.stations;
        ctx.lineWidth = isMid ? 1.5 : 1.25;
        const clampY = midDiff < -epsMid
          ? (p) => Math.min(0, p[1])
          : midDiff > epsMid
            ? (p) => Math.max(0, p[1])
            : (p) => p[1];
        strokePolyline(ctx, curve.points, sx, sy, clampY, (p) => p[2]);
      });

      // Curvature comb of the focused station (design loop): comb teeth
      // are the curve normals scaled by |kappa|; the section itself is
      // re-drawn white so the fair line reads over the station grid.
      const comb = state.showCurvatureComb ? state.combDoc : null;
      if (comb && Array.isArray(comb.points) && comb.points.length >= 2) {
        // body-plan convention: aft stations sit on the LEFT (-y); the
        // middship band uses the SAME epsMid as the station drawing, so
        // a station the stations classify as midship is never mirrored
        // (its starboard comb sits on the centreline anyway)
        const aft = Number(comb.station_m) < L / 2 - epsMid;
        const combFx = aft ? (p) => -p[0] : (p) => p[0];
        ctx.save();
        ctx.strokeStyle = "rgba(148, 163, 184, 0.62)";
        ctx.lineWidth = 0.55;
        (comb.comb || []).forEach((seg) => {
          ctx.beginPath();
          ctx.moveTo(sx(combFx(seg[0])), sy(seg[0][1]));
          ctx.lineTo(sx(combFx(seg[1])), sy(seg[1][1]));
          ctx.stroke();
        });
        ctx.strokeStyle = "#f1f5f9";
        ctx.lineWidth = 1.35;
        strokePolyline(ctx, comb.points, sx, sy, combFx, (p) => p[1]);
        ctx.restore();
      }
    } else if (view.id === "sheer") {
      // Station grid verticals aligned to hull length
      ctx.strokeStyle = "rgba(96, 165, 250, 0.18)";
      stationXs.forEach((stx) => {
        const isMid = Math.abs(stx - L / 2) <= 0.5;
        ctx.strokeStyle = isMid ? "rgba(226, 232, 240, 0.30)" : "rgba(96, 165, 250, 0.18)";
        ctx.beginPath();
        ctx.moveTo(sx(stx), sy(0));
        ctx.lineTo(sx(stx), sy(T));
        ctx.stroke();
      });

      // Baseline
      ctx.strokeStyle = "rgba(255, 255, 255, 0.22)";
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(0));
      ctx.lineTo(sx(L), sy(0));
      ctx.stroke();

      // Waterlines in Sheer (emerald)
      ctx.strokeStyle = LINE_COLORS.waterlines;
      ctx.lineWidth = 1.1;
      (groups.waterlines || []).forEach((curve) => {
        const half = halfBreadthRuns(curve.points, curve.closed);
        half.forEach((run) => strokePolyline(ctx, run, sx, sy, (p) => p[0], (p) => p[2]));
      });

      // Buttocks in Sheer (amber curves - bow/stern profile shape!)
      ctx.strokeStyle = LINE_COLORS.buttocks;
      ctx.lineWidth = 1.4;
      (groups.buttocks || []).forEach((curve) => {
        if (curveMeanY(curve) < -0.05) return; // starboard/port coincide in (x, z)
        strokePolyline(ctx, curve.points, sx, sy, (p) => p[0], (p) => p[2]);
      });
    } else if (view.id === "half") {
      // Station verticals aligned pixel-for-pixel with Sheer above
      stationXs.forEach((stx) => {
        const isMid = Math.abs(stx - L / 2) <= 0.5;
        ctx.strokeStyle = isMid ? "rgba(226, 232, 240, 0.30)" : "rgba(96, 165, 250, 0.18)";
        ctx.beginPath();
        ctx.moveTo(sx(stx), sy(0));
        ctx.lineTo(sx(stx), sy(halfB));
        ctx.stroke();
      });

      // Buttock horizontal guide lines (positive side only)
      ctx.strokeStyle = "rgba(251, 191, 36, 0.18)";
      buttYs.forEach((byv) => {
        ctx.beginPath();
        ctx.moveTo(sx(0), sy(byv));
        ctx.lineTo(sx(L), sy(byv));
        ctx.stroke();
      });

      // Centerline (y = 0) along bottom of half-breadth plan
      ctx.strokeStyle = "rgba(255, 255, 255, 0.28)";
      ctx.setLineDash([6, 3]);
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(0));
      ctx.lineTo(sx(L), sy(0));
      ctx.stroke();
      ctx.setLineDash([]);

      // Diagonals horizontal projection (dashed violet, subtle)
      ctx.save();
      ctx.strokeStyle = LINE_COLORS.diagonals;
      ctx.globalAlpha = 0.65;
      ctx.lineWidth = 1.05;
      ctx.setLineDash([4, 3]);
      (groups.diagonals || []).forEach((curve) => {
        const half = halfBreadthRuns(curve.points, curve.closed);
        half.forEach((run) => strokePolyline(ctx, run, sx, sy, (p) => p[0], (p) => p[1]));
      });
      ctx.restore();

      // True Half-Breadth Waterlines (0..+B/2 ONLY)
      ctx.strokeStyle = LINE_COLORS.waterlines;
      ctx.lineWidth = 1.4;
      (groups.waterlines || []).forEach((curve) => {
        const half = halfBreadthRuns(curve.points, curve.closed);
        half.forEach((run) => strokePolyline(ctx, run, sx, sy, (p) => p[0], (p) => p[1]));
      });
    }

    ctx.restore();

    // Crisp un-clipped view labels at top corners (zoom indicator per-view)
    ctx.fillStyle = "rgba(10, 10, 10, 0.88)";
    ctx.fillRect(bx + 1, by + 1, bw - 2, 21);
    ctx.font = '500 11.5px "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
    ctx.fillStyle = "#cbd5e1";
    ctx.fillText(view.name, bx + 10, by + 16);
    ctx.font = '11px "Segoe UI", "Microsoft YaHei", sans-serif';
    ctx.fillStyle = "#7f8da6";
    const metaText = vc.zoom > 1.04 ? `${view.meta} · ${vc.zoom.toFixed(1)}×` : view.meta;
    const metaW = ctx.measureText(metaText).width;
    ctx.fillText(metaText, bx + bw - metaW - 10, by + 16);
  });

  drawLinesOverlay();
}

function escHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function pointToSegDist(px, py, ax, ay, bx, by) {
  const dx = bx - ax;
  const dy = by - ay;
  const l2 = dx * dx + dy * dy;
  if (l2 <= 1e-12) return Math.hypot(px - ax, py - ay);
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / l2));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function polylineMinDist(px, py, pts, sx, sy, fx, fy, closed) {
  if (!pts || pts.length < 2) return Infinity;
  let best = Infinity;
  const n = closed ? pts.length : pts.length - 1;
  for (let i = 0; i < n; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % pts.length];
    const d = pointToSegDist(
      px, py,
      sx(fx(a)), sy(fy(a)),
      sx(fx(b)), sy(fy(b))
    );
    if (d < best) best = d;
  }
  return best;
}

function curveAxisUnit(kind) {
  if (kind === "stations") return { name: "横剖站线", coord: "x", unit: "m" };
  if (kind === "waterlines") return { name: "水线", coord: "z", unit: "m" };
  if (kind === "buttocks") return { name: "纵剖线", coord: "y", unit: "m" };
  return { name: "斜剖线", coord: "z₀", unit: "m (45°)" };
}

function showSelectedCurve3d() {
  disposeObject(state.highlight3dGroup);
  state.highlight3dGroup = null;
  const sel = state.selectedCurve;
  if (!sel || !sel.curve || !sel.curve.points || sel.curve.points.length < 2) return;

  const group = new THREE.Group();
  const col = new THREE.Color(LINE_COLORS[sel.kind] || "#ffffff");
  const pts = [];
  for (const p of sel.curve.points) {
    pts.push(new THREE.Vector3(p[0], p[1], p[2]));
  }
  const geom = new THREE.BufferGeometry().setFromPoints(pts);
  const haloMat = new THREE.LineBasicMaterial({
    color: 0xffffff,
    transparent: true,
    opacity: 0.96,
    depthTest: false,
  });
  const coreMat = new THREE.LineBasicMaterial({
    color: col,
    transparent: true,
    opacity: 1.0,
    depthTest: false,
  });
  const haloLine = sel.curve.closed ? new THREE.LineLoop(geom, haloMat) : new THREE.Line(geom, haloMat);
  const coreLine = sel.curve.closed ? new THREE.LineLoop(geom.clone(), coreMat) : new THREE.Line(geom.clone(), coreMat);
  haloLine.renderOrder = 10;
  coreLine.renderOrder = 11;
  group.add(haloLine);
  group.add(coreLine);
  state.highlight3dGroup = group;
  scene3d.add(group);
  applyHeel(state.heel);
}

function updateLinkedCurveBar() {
  const bar = $("linkedCurveBar");
  if (!bar) return;
  const sel = state.selectedCurve;
  if (!sel) {
    bar.hidden = true;
    bar.innerHTML = "";
    return;
  }
  const info = curveAxisUnit(sel.kind);
  const exp = state.teachingPack?.curve_explainers?.[sel.kind];
  const valStr = Number(sel.value).toFixed(2);
  bar.hidden = false;
  bar.innerHTML = `
    <div class="linked-curve-meta">
      <b>3D ↔ 2D 联动高亮：${escHtml(info.name)} · ${escHtml(info.coord)} = ${valStr} ${escHtml(info.unit)}</b>
      <span>${escHtml(exp ? `${exp.meaning} ${exp.watch}` : "三维船壳空间切片与下方三向型线图已同步点亮。")}</span>
    </div>
    <button type="button" id="clearLinkedBtn" class="linked-clear-btn">取消高亮</button>
  `;
  const btn = $("clearLinkedBtn");
  if (btn) btn.addEventListener("click", () => selectLinkedCurve(null, null));
}

function selectLinkedCurve(kind, curve, forceSelect = false) {
  if (!kind || !curve) {
    state.selectedCurve = null;
    showSelectedCurve3d();
    updateLinkedCurveBar();
    drawLinesOverlay();
    if (state.showCurvatureComb) refreshCurvatureComb();
    return;
  }
  const same =
    !forceSelect &&
    state.selectedCurve &&
    state.selectedCurve.kind === kind &&
    Math.abs(state.selectedCurve.value - curve.value) < 1e-4;
  if (same) {
    selectLinkedCurve(null, null);
    return;
  }
  state.selectedCurve = { kind, value: Number(curve.value), curve };
  markMissionDone("lines_3d_2d");
  showSelectedCurve3d();
  updateLinkedCurveBar();
  drawLinesOverlay();
  if (state.showCurvatureComb) refreshCurvatureComb();
}

function pickHull3dCurve(e) {
  const canvas = $("glCanvas");
  if (!canvas || !camera3d || !state.outerMeshes.length) return;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 1 || rect.height <= 1) return;
  const ndc = new THREE.Vector2(
    ((e.clientX - rect.left) / rect.width) * 2 - 1,
    -((e.clientY - rect.top) / rect.height) * 2 + 1
  );
  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(ndc, camera3d);

  // Pick editable subdivision control-cage sphere handles before shell curve lookup
  if (state.subdivCageGroup && state.subdivCageGroup.visible && state.subdivNodeMeshes.length) {
    const nodeHits = raycaster.intersectObjects(state.subdivNodeMeshes, false);
    if (nodeHits.length && Number.isInteger(nodeHits[0].object.userData?.subdivVertId)) {
      selectSubdivVertex(nodeHits[0].object.userData.subdivVertId);
      return;
    }
  }
  if (!state.linesGroups) return;
  const hits = raycaster.intersectObjects(state.outerMeshes, false);
  if (!hits.length) return;
  const localPt = state.hullGroup
    ? state.hullGroup.worldToLocal(hits[0].point.clone())
    : hits[0].point.clone();

  let best = null;
  let bestDist2 = Infinity;
  for (const kind of ["stations", "waterlines", "buttocks", "diagonals"]) {
    for (const curve of state.linesGroups[kind] || []) {
      const pts = curve.points || [];
      for (const p of pts) {
        const dx = p[0] - localPt.x;
        const dy = p[1] - localPt.y;
        const dz = p[2] - localPt.z;
        const d2 = dx * dx + dy * dy + dz * dz;
        if (d2 < bestDist2) {
          bestDist2 = d2;
          best = { kind, curve };
        }
      }
    }
  }
  if (best) selectLinkedCurve(best.kind, best.curve, true);
}

function pickLines2dCurve(px, py) {
  const groups = state.linesGroups;
  const snap = state.snapshot;
  if (!groups || !snap || !linesCam.boxes.length) return;
  const hit = linesCam.boxes.find(
    (b) => px >= b.bx && px <= b.bx + b.bw && py >= b.by + 22 && py <= b.by + b.bh
  );
  if (!hit) return;

  const { view, sx, sy } = hit;
  const L = snap.lpp_m;
  const halfB = snap.beam_m / 2;
  const T = snap.draft_m;
  let best = null;
  let bestScore = Infinity;
  const consider = (kind, curve, dist, penalty = 0) => {
    const score = dist + penalty;
    if (dist <= 11 && score < bestScore) {
      bestScore = score;
      best = { kind, curve };
    }
  };

  if (view.id === "body") {
    const epsMid = L * 0.002;
    (groups.stations || []).forEach((curve) => {
      if (!curve.points || curve.points.length < 2) return;
      const meanY = curveMeanY(curve);
      const midDiff = curve.value - L / 2;
      if (midDiff < -epsMid && meanY > 0.05) return;
      if (midDiff > epsMid && meanY < -0.05) return;
      const clampY = midDiff < -epsMid
        ? (p) => Math.min(0, p[1])
        : midDiff > epsMid
          ? (p) => Math.max(0, p[1])
          : (p) => p[1];
      consider("stations", curve, polylineMinDist(px, py, curve.points, sx, sy, clampY, (p) => p[2], curve.closed));
    });
    (groups.waterlines || []).forEach((curve) => {
      const d = pointToSegDist(px, py, sx(-halfB), sy(curve.value), sx(halfB), sy(curve.value));
      consider("waterlines", curve, d, 2.0);
    });
    (groups.buttocks || []).forEach((curve) => {
      for (const sgn of [-1, 1]) {
        const d = pointToSegDist(px, py, sx(sgn * curve.value), sy(0), sx(sgn * curve.value), sy(T));
        consider("buttocks", curve, d, 2.2);
      }
    });
    (groups.diagonals || []).forEach((curve) => {
      for (const sgn of [-1, 1]) {
        const d = pointToSegDist(px, py, sx(0), sy(curve.value), sx(sgn * halfB), sy(curve.value - halfB));
        consider("diagonals", curve, d, 1.5);
      }
    });
  } else if (view.id === "sheer") {
    (groups.buttocks || []).forEach((curve) => {
      if (curveMeanY(curve) < -0.05) return;
      consider("buttocks", curve, polylineMinDist(px, py, curve.points, sx, sy, (p) => p[0], (p) => p[2], curve.closed));
    });
    (groups.waterlines || []).forEach((curve) => {
      halfBreadthRuns(curve.points, curve.closed).forEach((run) => {
        consider("waterlines", curve, polylineMinDist(px, py, run, sx, sy, (p) => p[0], (p) => p[2], false));
      });
    });
    (groups.stations || []).forEach((curve) => {
      const d = pointToSegDist(px, py, sx(curve.value), sy(0), sx(curve.value), sy(T));
      consider("stations", curve, d, 2.2);
    });
  } else if (view.id === "half") {
    (groups.waterlines || []).forEach((curve) => {
      halfBreadthRuns(curve.points, curve.closed).forEach((run) => {
        consider("waterlines", curve, polylineMinDist(px, py, run, sx, sy, (p) => p[0], (p) => p[1], false));
      });
    });
    (groups.diagonals || []).forEach((curve) => {
      halfBreadthRuns(curve.points, curve.closed).forEach((run) => {
        consider("diagonals", curve, polylineMinDist(px, py, run, sx, sy, (p) => p[0], (p) => p[1], false), 0.5);
      });
    });
    (groups.buttocks || []).forEach((curve) => {
      const d = pointToSegDist(px, py, sx(0), sy(curve.value), sx(L), sy(curve.value));
      consider("buttocks", curve, d, 2.0);
    });
    (groups.stations || []).forEach((curve) => {
      const d = pointToSegDist(px, py, sx(curve.value), sy(0), sx(curve.value), sy(halfB));
      consider("stations", curve, d, 2.2);
    });
  }

  if (best) selectLinkedCurve(best.kind, best.curve);
  else selectLinkedCurve(null, null);
}

function drawLinesOverlay() {
  const overlay = $("linesOverlayCanvas");
  const lay = linesCam.layout;
  if (!overlay || !lay || !linesCam.boxes.length) return;
  const targetW = Math.round(lay.cssW * lay.dpr);
  const targetH = Math.round(lay.cssH * lay.dpr);
  if (overlay.width !== targetW || overlay.height !== targetH) {
    overlay.width = targetW;
    overlay.height = targetH;
  }
  const ctx = overlay.getContext("2d");
  ctx.setTransform(lay.dpr, 0, 0, lay.dpr, 0, 0);
  ctx.clearRect(0, 0, lay.cssW, lay.cssH);

  const activeDraft = state.draft ?? lay.T;
  const tSlope = Math.tan(((state.trim || 0) * Math.PI) / 180);
  const sel = state.selectedCurve;

  for (const box of linesCam.boxes) {
    const { view, sx, sy, bx, by, bw, bh } = box;
    ctx.save();
    ctx.beginPath();
    ctx.rect(bx + 1, by + 22, bw - 2, bh - 23);
    ctx.clip();

    if (view.id === "body") {
      const wy = sy(activeDraft);
      ctx.strokeStyle = "#f0f0f0";
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(sx(-lay.halfB), wy);
      ctx.lineTo(sx(lay.halfB), wy);
      ctx.stroke();
      ctx.setLineDash([]);
    } else if (view.id === "sheer") {
      const zAft = activeDraft + tSlope * (0 - lay.L / 2);
      const zFwd = activeDraft + tSlope * (lay.L - lay.L / 2);
      ctx.strokeStyle = "#f0f0f0";
      ctx.lineWidth = 1.3;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(sx(0), sy(zAft));
      ctx.lineTo(sx(lay.L), sy(zFwd));
      ctx.stroke();
      ctx.setLineDash([]);
    }

    if (sel && sel.curve) {
      const strokeSel = (fn) => {
        ctx.save();
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.strokeStyle = "rgba(255, 255, 255, 0.90)";
        ctx.lineWidth = 4.2;
        fn();
        ctx.strokeStyle = LINE_COLORS[sel.kind] || "#ffffff";
        ctx.lineWidth = 2.1;
        fn();
        ctx.restore();
      };
      if (sel.kind === "stations") {
        if (view.id === "body") {
          const midDiff = sel.value - lay.L / 2;
          const clampY = midDiff < -(lay.L * 0.002)
            ? (p) => Math.min(0, p[1])
            : midDiff > lay.L * 0.002
              ? (p) => Math.max(0, p[1])
              : (p) => p[1];
          strokeSel(() => strokePolyline(ctx, sel.curve.points, sx, sy, clampY, (p) => p[2]));
        } else {
          strokeSel(() => {
            ctx.beginPath();
            ctx.moveTo(sx(sel.value), sy(0));
            ctx.lineTo(sx(sel.value), sy(view.id === "sheer" ? lay.T : lay.halfB));
            ctx.stroke();
          });
        }
      } else if (sel.kind === "waterlines") {
        if (view.id === "body") {
          strokeSel(() => {
            ctx.beginPath();
            ctx.moveTo(sx(-lay.halfB), sy(sel.value));
            ctx.lineTo(sx(lay.halfB), sy(sel.value));
            ctx.stroke();
          });
        } else {
          const half = halfBreadthRuns(sel.curve.points, sel.curve.closed);
          const fy = view.id === "sheer" ? (p) => p[2] : (p) => p[1];
          strokeSel(() => half.forEach((run) => strokePolyline(ctx, run, sx, sy, (p) => p[0], fy)));
        }
      } else if (sel.kind === "buttocks") {
        if (view.id === "sheer") {
          strokeSel(() => strokePolyline(ctx, sel.curve.points, sx, sy, (p) => p[0], (p) => p[2]));
        } else if (view.id === "body") {
          strokeSel(() => {
            for (const sgn of [-1, 1]) {
              ctx.beginPath();
              ctx.moveTo(sx(sgn * sel.value), sy(0));
              ctx.lineTo(sx(sgn * sel.value), sy(lay.T));
              ctx.stroke();
            }
          });
        } else {
          strokeSel(() => {
            ctx.beginPath();
            ctx.moveTo(sx(0), sy(sel.value));
            ctx.lineTo(sx(lay.L), sy(sel.value));
            ctx.stroke();
          });
        }
      } else if (sel.kind === "diagonals") {
        if (view.id === "half") {
          const half = halfBreadthRuns(sel.curve.points, sel.curve.closed);
          strokeSel(() => half.forEach((run) => strokePolyline(ctx, run, sx, sy, (p) => p[0], (p) => p[1])));
        } else if (view.id === "body") {
          strokeSel(() => {
            for (const sgn of [-1, 1]) {
              ctx.beginPath();
              ctx.moveTo(sx(0), sy(sel.value));
              ctx.lineTo(sx(sgn * lay.halfB), sy(sel.value - lay.halfB));
              ctx.stroke();
            }
          });
        }
      }
    }

    if (
      linesCam.hoverX !== null &&
      linesCam.hoverX >= bx &&
      linesCam.hoverX <= bx + bw &&
      linesCam.hoverY >= by + 22 &&
      linesCam.hoverY <= by + bh
    ) {
      ctx.strokeStyle = "rgba(56, 189, 248, 0.35)";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(linesCam.hoverX, by + 22);
      ctx.lineTo(linesCam.hoverX, by + bh);
      ctx.moveTo(bx, linesCam.hoverY);
      ctx.lineTo(bx + bw, linesCam.hoverY);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.restore();
  }
}

function hitLineBox(px, py) {
  return linesCam.boxes.find(
    (b) => px >= b.bx && px <= b.bx + b.bw && py >= b.by && py <= b.by + b.bh
  );
}

function updateLinesProbe(px, py) {
  const probe = $("linesProbe");
  if (!probe) return;
  if (px === null || py === null) {
    probe.textContent = "单图独立滚轮缩放 · 拖动平移 · 双击复位";
    return;
  }
  const hit = linesCam.boxes.find(
    (b) => px >= b.bx && px <= b.bx + b.bw && py >= b.by + 22 && py <= b.by + b.bh
  );
  if (!hit) {
    probe.textContent = "单图独立滚轮缩放 · 拖动平移 · 双击复位";
    return;
  }
  const [xlo, xhi] = hit.view.xr;
  const [ylo, yhi] = hit.view.yr;
  const sx0 = hit.sx(xlo), sx1 = hit.sx(xhi);
  const sy0 = hit.sy(ylo), sy1 = hit.sy(yhi);
  const vx = xlo + ((px - sx0) / (sx1 - sx0 || 1)) * (xhi - xlo);
  const vy = ylo + ((py - sy0) / (sy1 - sy0 || 1)) * (yhi - ylo);
  if (hit.view.id === "body") {
    probe.textContent = `y = ${vx.toFixed(2)} m · z = ${vy.toFixed(2)} m`;
  } else if (hit.view.id === "sheer") {
    probe.textContent = `x = ${vx.toFixed(2)} m · z = ${vy.toFixed(2)} m`;
  } else {
    probe.textContent = `x = ${vx.toFixed(2)} m · 半宽 y = ${vy.toFixed(2)} m`;
  }
}

function resetLinesView(onlyId) {
  const targets = onlyId && linesCam.views[onlyId] ? [onlyId] : ["body", "sheer", "half"];
  for (const id of targets) {
    linesCam.views[id].zoom = 1.0;
    linesCam.views[id].panX = 0;
    linesCam.views[id].panY = 0;
  }
  if (state.linesGroups && state.snapshot) {
    drawLines(state.linesGroups, state.snapshot);
  }
  updateLinesProbe(null, null);
}

function initLinesInteraction() {
  const canvas = $("linesCanvas");
  if (!canvas) return;
  updateLinesProbe(null, null);

  canvas.addEventListener("pointerdown", (e) => {
    const rect = canvas.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;
    const hit = hitLineBox(px, py);
    if (!hit) return;
    linesCam.drag = true;
    linesCam.activeViewId = hit.view.id;
    linesCam.pointerId = e.pointerId;
    linesCam.lx = e.clientX;
    linesCam.ly = e.clientY;
    linesCam.downX = e.clientX;
    linesCam.downY = e.clientY;
    try {
      canvas.setPointerCapture(e.pointerId);
    } catch (_) {
      // ignore if unsupported
    }
    canvas.classList.add("is-panning");
  });

  const stopLinesDrag = (e) => {
    if (!linesCam.drag) return;
    if (linesCam.pointerId !== null && e && e.pointerId !== undefined && e.pointerId !== linesCam.pointerId) {
      return;
    }
    const wasClick =
      e &&
      e.type === "pointerup" &&
      e.button === 0 &&
      Math.hypot(e.clientX - linesCam.downX, e.clientY - linesCam.downY) < 5;
    linesCam.drag = false;
    linesCam.activeViewId = null;
    linesCam.pointerId = null;
    canvas.classList.remove("is-panning");
    if (wasClick) {
      const rect = canvas.getBoundingClientRect();
      pickLines2dCurve(e.clientX - rect.left, e.clientY - rect.top);
    }
  };

  window.addEventListener("pointerup", stopLinesDrag);
  window.addEventListener("pointercancel", stopLinesDrag);

  window.addEventListener("pointermove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;
    if (linesCam.drag && linesCam.activeViewId) {
      if (linesCam.pointerId !== null && e.pointerId !== linesCam.pointerId) return;
      const dx = e.clientX - linesCam.lx;
      const dy = e.clientY - linesCam.ly;
      linesCam.lx = e.clientX;
      linesCam.ly = e.clientY;
      const vc = linesCam.views[linesCam.activeViewId];
      if (vc) {
        vc.panX += dx;
        vc.panY += dy;
      }
      if (state.linesGroups && state.snapshot) {
        drawLines(state.linesGroups, state.snapshot);
      }
      return;
    }
    if (px >= 0 && px <= rect.width && py >= 0 && py <= rect.height) {
      linesCam.hoverX = px;
      linesCam.hoverY = py;
      updateLinesProbe(px, py);
      drawLinesOverlay();
    } else if (linesCam.hoverX !== null) {
      linesCam.hoverX = null;
      linesCam.hoverY = null;
      updateLinesProbe(null, null);
      drawLinesOverlay();
    }
  });

  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const px = e.clientX - rect.left;
      const py = e.clientY - rect.top;
      const hit = hitLineBox(px, py);
      if (!hit) return;
      const vc = linesCam.views[hit.view.id];
      const step = e.deltaMode === 1 ? e.deltaY * 28 : e.deltaY;
      const factor = Math.exp(-step * 0.0018);
      const oldZoom = vc.zoom;
      const newZoom = Math.max(0.85, Math.min(16.0, oldZoom * factor));
      const ratio = newZoom / oldZoom;
      vc.panX = px - hit.cxView - (px - hit.cxView - vc.panX) * ratio;
      vc.panY = py - hit.cyView - (py - hit.cyView - vc.panY) * ratio;
      vc.zoom = newZoom;
      if (state.linesGroups && state.snapshot) {
        drawLines(state.linesGroups, state.snapshot);
        updateLinesProbe(px, py);
      }
    },
    { passive: false }
  );

  canvas.addEventListener("dblclick", (e) => {
    const rect = canvas.getBoundingClientRect();
    const hit = hitLineBox(e.clientX - rect.left, e.clientY - rect.top);
    resetLinesView(hit ? hit.view.id : null);
  });
}

/* ------------------------------------------------------------------ */
/* Right Inspector Tables & Teaching Card                             */
function fmtCell(num, unit) {
  return unit ? `${num}<span class="cell-unit">${unit}</span>` : num;
}

function renderHydro(doc) {
  const h = doc.hydrostatics;
  const rows = [
    ["吃水 T", fmtCell(h.draft_m.toFixed(3), "m")],
    ["排水体积 ∇", fmtCell(h.volume_m3.toFixed(2), "m³")],
    ["方形系数 Cb", fmtCell(h.cb.toFixed(4), "")],
    ["水线面面积 Aw", fmtCell(h.aw_m2.toFixed(2), "m²")],
    ["浮心高 KB", fmtCell(h.kb_m.toFixed(3), "m")],
    ["横稳心半径 BMT", fmtCell(h.bmt_m.toFixed(3), "m")],
    ["纵稳心半径 BML", fmtCell(h.bml_m.toFixed(2), "m")],
    ["每厘米吃水吨数 TPC", fmtCell(h.tpc.toFixed(3), "t/cm")],
    ["浮心纵向 LCB", h.lcb_pct === null ? "—" : fmtCell(h.lcb_pct.toFixed(3), "%Lpp")],
  ];
  $("hydroTable").innerHTML = rows
    .map((r) => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`)
    .join("");
}

function markMissionDone(stepId) {
  if (!stepId) return;
  if (!state.curriculumDone.has(stepId)) {
    state.curriculumDone.add(stepId);
    renderCurriculum();
  }
}

async function loadTeachingPack() {
  if (state.teachingPack) return state.teachingPack;
  try {
    const doc = await api("/api/teaching/guide");
    state.teachingPack = doc;
    updateLinkedCurveBar();
    renderCurriculum();
    renderGlossary();
  } catch (_) {
    // non-fatal during shutdown
  }
  return state.teachingPack;
}

function renderCurriculum() {
  const wrap = $("curriculumSteps");
  const prog = $("curriculumProgress");
  const steps = state.teachingPack?.curriculum || [];
  if (!wrap) return;
  if (prog) prog.textContent = `${state.curriculumDone.size} / ${steps.length || 5}`;
  if (!steps.length) {
    wrap.innerHTML = "";
    return;
  }
  wrap.innerHTML = steps
    .map((s) => {
      const done = state.curriculumDone.has(s.step_id);
      const active = state.activeMission === s.step_id;
      return `
        <div class="mission-item ${done ? "is-done" : ""} ${active ? "is-active" : ""}" data-mission="${escHtml(s.step_id)}">
          <div class="mission-title">
            <span>${escHtml(s.title)}</span>
            <span class="mission-status">${done ? "已完成" : "待体验"}</span>
          </div>
          ${active ? `
            <div class="mission-body">
              <div><b>目标：</b>${escHtml(s.goal_zh)}</div>
              <div><b>操作：</b>${escHtml(s.action_zh)}</div>
              <div><b>观察：</b>${escHtml(s.watch_zh)}</div>
              <button type="button" class="mission-act-btn" data-mission-act="${escHtml(s.step_id)}" data-cam="${escHtml(s.recommended_cam || "iso")}">按此关视角定位 / 演练</button>
            </div>
          ` : ""}
        </div>`;
    })
    .join("");
  wrap.querySelectorAll(".mission-item").forEach((el) => {
    el.addEventListener("click", (ev) => {
      if (ev.target.closest("[data-mission-act]")) return;
      state.activeMission = el.dataset.mission;
      if (state.activeMission === "calcbook") markMissionDone("calcbook");
      renderCurriculum();
    });
  });
  wrap.querySelectorAll("[data-mission-act]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.missionAct;
      const cam = btn.dataset.cam || "iso";
      if (typeof applyCamPreset === "function") applyCamPreset(cam);
      if (id === "dimensions") markMissionDone("dimensions");
      if (id === "lines_3d_2d") {
        if (!state.showSurfaceLines) $("surfaceLinesBtn")?.click();
      } else if (id === "stability_capsize") {
        $("stabilitySection")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } else if (id === "calcbook") {
        markMissionDone("calcbook");
      }
      renderCurriculum();
    });
  });
}

function renderGlossary() {
  const list = $("glossaryList");
  const filterInput = $("glossaryFilter");
  if (!list) return;
  const items = state.teachingPack?.glossary_qa || [];
  const q = (filterInput?.value || "").trim().toLowerCase();
  const matched = q
    ? items.filter((it) =>
        `${it.question} ${it.answer} ${it.formula_hint}`.toLowerCase().includes(q)
      )
    : items;
  if (!matched.length) {
    list.innerHTML = `<div class="glossary-item"><div class="glossary-ref">未匹配到词条，试试「重心」「GM」「Cb」「站线」「干舷」。</div></div>`;
    return;
  }
  list.innerHTML = matched
    .map(
      (it) => `
      <details class="glossary-item">
        <summary>${escHtml(it.question)}</summary>
        <p class="glossary-ans">${escHtml(it.answer)}</p>
        <div class="glossary-ref">${escHtml(it.formula_hint)} · 出处：${escHtml(it.whitelist_ref)}</div>
      </details>`
    )
    .join("");
}

function renderTeaching(doc, title) {
  const box = $("teachingBox");
  const modeChecked = $("modeTeaching").checked;
  const teaching = doc?.teaching;
  if (!modeChecked || (!teaching && !state.teachingPack)) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  if (teaching) {
    $("teachingTitle").textContent = `教学注释（${title}）`;
    $("teachingNotes").innerHTML = teaching.notes.map((n) => `<li>${escHtml(n)}</li>`).join("");
    $("teachingSources").textContent = "出处：" + teaching.sources.join("；");
  }
  loadTeachingPack().then(() => {
    renderCurriculum();
    renderGlossary();
  });
}

function setHeelDeg(deg) {
  const clamped = Math.max(-30, Math.min(30, Number(deg) || 0));
  const hs = $("heelSlider");
  if (!hs) return;
  hs.value = Math.round(clamped * 10);
  scheduleHeel();
}

function drawGzCurve(doc) {
  const canvas = $("gzCanvas");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const cssW = rect.width > 40 ? Math.round(rect.width) : 340;
  const cssH = rect.height > 40 ? Math.round(rect.height) : 145;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  if (!doc || !doc.points || !doc.points.length) return;
  const pts = doc.points;
  const padL = 34, padR = 10, padT = 14, padB = 22;
  const iw = Math.max(40, cssW - padL - padR);
  const ih = Math.max(30, cssH - padT - padB);
  const vals = pts.map((p) => Number(p.gz_m));
  const yMin = Math.min(-0.35, Math.min(...vals) * 1.12);
  const yMax = Math.max(0.45, Math.max(...vals) * 1.15);
  const xpx = (a) => padL + (Math.max(0, Math.min(80, a)) / 80) * iw;
  const ypx = (v) => padT + ((yMax - v) / (yMax - yMin || 1)) * ih;

  const y0 = ypx(0);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.28)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(padL, y0);
  ctx.lineTo(padL + iw, y0);
  ctx.stroke();

  const yImo = ypx(0.2);
  if (yImo >= padT && yImo <= padT + ih) {
    ctx.strokeStyle = "rgba(52, 211, 153, 0.45)";
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(xpx(30), yImo);
    ctx.lineTo(xpx(80), yImo);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  ctx.fillStyle = "#7a7a7a";
  ctx.font = '10px "Segoe UI", "Microsoft YaHei", sans-serif';
  ctx.fillText("0°", padL - 4, cssH - 6);
  ctx.fillText("30°", xpx(30) - 8, cssH - 6);
  ctx.fillText("60°", xpx(60) - 8, cssH - 6);
  ctx.fillText("80°", xpx(80) - 16, cssH - 6);
  ctx.fillText(`${yMax.toFixed(1)}m`, 3, padT + 8);
  ctx.fillText("0", 14, y0 + 3);
  if (yMin < -0.1) ctx.fillText(`${yMin.toFixed(1)}`, 3, padT + ih);

  ctx.beginPath();
  ctx.moveTo(xpx(pts[0].angle_deg), y0);
  pts.forEach((p) => ctx.lineTo(xpx(p.angle_deg), ypx(p.gz_m)));
  ctx.lineTo(xpx(pts[pts.length - 1].angle_deg), y0);
  ctx.closePath();
  ctx.fillStyle = doc.capsizing_warning
    ? "rgba(239, 68, 68, 0.16)"
    : "rgba(96, 165, 250, 0.14)";
  ctx.fill();

  ctx.lineWidth = 2;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i];
    const b = pts[i + 1];
    ctx.strokeStyle = a.gz_m < 0 || b.gz_m < 0 ? "#ef4444" : "#f5f5f5";
    ctx.beginPath();
    ctx.moveTo(xpx(a.angle_deg), ypx(a.gz_m));
    ctx.lineTo(xpx(b.angle_deg), ypx(b.gz_m));
    ctx.stroke();
  }

  const absHeel = Math.min(80, Math.abs(state.heel || 0));
  const hx = xpx(absHeel);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.50)";
  ctx.setLineDash([2, 2]);
  ctx.beginPath();
  ctx.moveTo(hx, padT);
  ctx.lineTo(hx, padT + ih);
  ctx.stroke();
  ctx.setLineDash([]);
}

function renderStability(doc) {
  state.stabilityDoc = doc;
  const badge = $("gmBadge");
  const eq = $("gmEquation");
  const tbl = $("stabilityTable");
  if (!doc) {
    if (badge) { badge.textContent = "—"; badge.classList.remove("is-danger"); }
    if (eq) { eq.textContent = ""; eq.classList.remove("is-capsize"); }
    if (tbl) tbl.innerHTML = "";
    drawGzCurve(null);
    return;
  }

  state.kgM = doc.kg_m;
  const slider = $("kgSlider");
  if (slider) {
    const minMm = Math.max(100, Math.round(Math.min(doc.kb_m * 0.3, doc.kg_m * 0.5) * 1000));
    const maxMm = Math.max(minMm + 500, Math.round((doc.depth_m - 0.35) * 1000));
    slider.min = minMm;
    slider.max = maxMm;
    slider.value = Math.max(minMm, Math.min(maxMm, Math.round(doc.kg_m * 1000)));
    syncRangeTrack(slider);
  }
  if ($("kgLabel")) $("kgLabel").textContent = `${doc.kg_m.toFixed(2)} m`;

  if (badge) {
    if (doc.capsizing_warning) {
      badge.textContent = `GM ${doc.gm0_m.toFixed(2)} m · 倾覆风险`;
      badge.classList.add("is-danger");
    } else if (doc.marginal_warning) {
      badge.textContent = `GM +${doc.gm0_m.toFixed(2)} m · 偏小`;
      badge.classList.remove("is-danger");
    } else {
      badge.textContent = `GM +${doc.gm0_m.toFixed(2)} m · 正常`;
      badge.classList.remove("is-danger");
    }
  }

  if (eq) {
    eq.classList.toggle("is-capsize", Boolean(doc.capsizing_warning));
    eq.textContent =
      `KB ${doc.kb_m.toFixed(2)} + BMT ${doc.bmt_m.toFixed(2)} = KM ${doc.km_m.toFixed(2)} m；` +
      `GM = KM − KG(${doc.kg_m.toFixed(2)}) = ${doc.gm0_m >= 0 ? "+" : ""}${doc.gm0_m.toFixed(2)} m` +
      (doc.capsizing_warning
        ? "（负初稳性：船略歪即倾覆/产生横倾角）"
        : doc.marginal_warning
          ? "（低于 IMO 0.15 m 最低门限）"
          : "");
  }

  if (tbl) {
    const critMap = {};
    for (const c of doc.criteria || []) critMap[c.criterion_id] = c;
    const c1 = critMap["IS Code 2.2.1(a)"];
    const c2 = critMap["IS Code 2.2.2"];
    const rows = [
      ["最大复原力臂 GZmax", fmtCell(doc.gz_max_m.toFixed(3), `m @ ${doc.angle_max_deg.toFixed(1)}°`)],
      ["稳性消失角", doc.angle_vanishing_deg == null ? "> 80° / 无正段" : fmtCell(doc.angle_vanishing_deg.toFixed(1), "°")],
      ["IS Code 0~30° 面积", c1 ? fmtCell(c1.actual.toFixed(3), `m·rad (${c1.passed ? "通过" : "不通过"})`) : "—"],
      ["IS Code 30° 力臂", c2 ? fmtCell(c2.actual.toFixed(3), `m (${c2.passed ? "通过" : "不通过"})`) : "—"],
      ["IMO IS Code 2.2 总判", doc.all_passed ? "全部通过" : "存在不通过项"],
    ];
    tbl.innerHTML = rows.map((r) => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join("");
  }

  drawGzCurve(doc);
}

async function refreshStability(resetKg = false) {
  if (!state.hullId || !state.snapshot || state.modelId) return;
  if (state.stabilityCtrl) state.stabilityCtrl.abort();
  const ctrl = new AbortController();
  state.stabilityCtrl = ctrl;
  const draft = Number($("draftSlider").value) / 1000;
  const mode = $("modeTeaching").checked ? "teaching" : "engineering";
  const kgParam = !resetKg && state.kgM != null ? `&kg=${state.kgM}` : "";
  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/stability?draft=${draft}${kgParam}&mode=${mode}`,
      ctrl.signal
    );
    renderStability(doc);
    renderTeaching(doc, "完整稳性与倾覆演练");
  } catch (err) {
    if (err.name === "AbortError") return;
    if (err.isRefusal && !resetKg) {
      state.kgM = null;
      await refreshStability(true);
    } else if (!err.isRefusal) {
      throw err;
    }
  }
}

function scheduleKg() {
  if (!state.hullId || !state.snapshot || state.modelId) return;
  const slider = $("kgSlider");
  syncRangeTrack(slider);
  const kg = Number(slider.value) / 1000;
  state.kgM = kg;
  if ($("kgLabel")) $("kgLabel").textContent = `${kg.toFixed(2)} m`;
  markMissionDone("stability_capsize");
  clearTimeout(state.kgTimer);
  state.kgTimer = setTimeout(() => refreshStability(false), 110);
}

async function applyKgPreset(kind) {
  if (!state.stabilityDoc) await refreshStability(true);
  const doc = state.stabilityDoc;
  if (!doc) return;
  let targetKg = doc.km_m * 0.55;
  if (kind === "marginal") targetKg = Math.max(0.2, doc.km_m - 0.1);
  else if (kind === "capsize") targetKg = Math.min(doc.depth_m - 0.45, doc.km_m + 0.8);
  else targetKg = Math.max(doc.kb_m * 0.4, Math.min(doc.km_m * 0.6, doc.depth_m - 0.8));

  state.kgM = Number(targetKg.toFixed(3));
  markMissionDone("stability_capsize");
  await refreshStability(false);
  if (kind === "capsize" && Math.abs(state.heel || 0) < 1.0) {
    setHeelDeg(12);
  } else if (kind === "safe" && Math.abs(state.heel || 0) > 0.1) {
    setHeelDeg(0);
  }
}

function renderTrim(doc) {
  const b = doc.buoyancy;
  const isHeeled = Math.abs(b.heel_deg || 0) > 1e-9;
  // a heeled attitude reads the single-path B2 chain: -1.0 means "no
  // two-path residual measured", never a fabricated zero
  const relCell = b.volume_rel_diff < 0
    ? fmtCell("—", "单路径（横倾态）")
    : fmtCell((b.volume_rel_diff * 100).toFixed(4), "%");
  const rows = [
    ["排水体积 ∇", fmtCell(b.volume_m3.toFixed(2), "m³")],
    ["浮心纵向 LCB", fmtCell(b.lcb_m.toFixed(3), "m（自艉垂线）")],
    ["浮心高 VCB", fmtCell(b.vcb_m.toFixed(3), "m")],
  ];
  if (isHeeled && b.tcb_m != null) {
    rows.push(["浮心横向 TCB", fmtCell(b.tcb_m.toFixed(3), "m（右舷为正）")]);
  }
  rows.push(["双路径互差", relCell]);
  $("trimTable").innerHTML = rows
    .map((r) => `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`)
    .join("");
}

/* ------------------------------------------------------------------ */
/* Data lifecycle                                                     */
async function refreshHull() {
  if (!state.hullId) return;
  const doc = await api(`/api/hull/${encodeURIComponent(state.hullId)}`);
  state.snapshot = doc.snapshot;
  state.mesh = doc.mesh;
  state.subdivNet = doc.subdiv || null;
  state.combKey = "";   // a new hull/cage: refetch the comb on the next refresh
  const snap = doc.snapshot;
  renderVesselDims(snap);
  resetLinesView();
  if (state.modelGroup) {
    disposeObject(state.modelGroup);
    state.modelGroup = null;
    state.modelId = "";
    $("modelSelect").value = "";
    $("hudAttitude").textContent = "";
  }

  const slider = $("draftSlider");
  slider.min = Math.round(snap.draft_m * 100);
  slider.max = Math.round(snap.draft_m * 1000);
  // open at a partial-load waterline (~62 % depth): both the topsides
  // and the antifouling paint are visible - the full-depth tabulated
  // top row would sink the hull to its deck edge
  slider.value = Math.round(
    Number(slider.min) + 0.62 * (Number(slider.max) - Number(slider.min)));
  syncRangeTrack(slider);
  state.draft = Number(slider.value) / 1000;
  $("draftLabel").textContent = `${state.draft.toFixed(2)} m`;

  const trimSlider = $("trimSlider");
  trimSlider.value = 0;
  syncRangeTrack(trimSlider);
  state.trim = 0;
  const heelSlider = $("heelSlider");
  heelSlider.value = 0;
  syncRangeTrack(heelSlider);
  state.heel = 0;
  $("trimLabel").textContent = "0.0°";

  updateHudAttitude();
  showHull(doc.mesh, doc.snapshot);
  syncSubdivPanel(state.subdivNet, doc.mesh?.fairness);
  setHullPanelsVisible(true);
  // A轮: prefill the plate-unfold window from this ship's principals
  // but do NOT auto-run it - the default window sits midship where a
  // conventional shell is doubly curved, so auto-running just opened
  // the page with a red refusal nobody asked for (review round)
  clearUnfoldCard();
  state.kgM = null;
  state.stabilityDoc = null;
  $("unfoldX").value =
    `${(snap.lpp_m * 0.25).toFixed(0)}:${(snap.lpp_m * 0.75).toFixed(0)}`;
  $("unfoldZ").value = `0:${(snap.draft_m / 2).toFixed(1)}`;
  await Promise.allSettled([refreshHydro(), refreshLines(), refreshStability(true)]);
}

async function refreshHydro(withTrim = true) {
  if (!state.hullId) return;
  if (state.hydroCtrl) state.hydroCtrl.abort();
  const ctrl = new AbortController();
  state.hydroCtrl = ctrl;
  const draft = Number($("draftSlider").value) / 1000;
  $("draftLabel").textContent = `${draft.toFixed(2)} m`;
  const mode = $("modeTeaching").checked ? "teaching" : "engineering";
  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/hydrostatics?draft=${draft}&mode=${mode}`,
      ctrl.signal
    );
    state.draft = draft;
    updateHudAttitude();
    renderHydro(doc);
    renderTeaching(doc, "正浮静水力");
    if (withTrim) await refreshTrim();
  } catch (err) {
    if (err.name !== "AbortError" && !err.isRefusal) throw err;
  }
}

async function refreshTrim() {
  if (!state.hullId || !state.snapshot) return;
  if (state.trimCtrl) state.trimCtrl.abort();
  const ctrl = new AbortController();
  state.trimCtrl = ctrl;
  const draft = Number($("draftSlider").value) / 1000;
  const trim = Number($("trimSlider").value) / 10;
  const heel = Number($("heelSlider").value) / 10;
  $("trimLabel").textContent = fmtTrim(trim)
    + (Math.abs(heel) > 1e-9 ? ` / ${heel > 0 ? "+" : ""}${heel.toFixed(1)}°` : "");
  state.trim = trim;
  state.heel = heel;
  updateHudAttitude();
  const mode = $("modeTeaching").checked ? "teaching" : "engineering";
  const hints = [];
  if (Math.abs(draft - state.snapshot.draft_m) < 0.05 && trim !== 0) {
    hints.push("当前吃水正处于型值表最顶水线，先将吃水滑块往左调低一点，再调纵倾即可。");
  }
  if (Math.abs(draft - state.snapshot.draft_m) < 0.05 && Math.abs(heel) > 1e-9) {
    hints.push("当前吃水正处于型值表最顶水线，先将吃水滑块往左调低一点，再调横倾即可。");
  }
  const hint = hints.join(" ");
  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/attitude?draft=${draft}&trim=${trim}&heel=${heel}&mode=${mode}`,
      ctrl.signal,
      hint
    );
    renderTrim(doc);
    renderTeaching(doc, "带纵倾 / 横倾浮态");
    showWater(draft, trim, heel);
    drawLinesOverlay();
  } catch (err) {
    if (err.name !== "AbortError" && !err.isRefusal) throw err;
  }
}

async function refreshLines() {
  if (!state.hullId || !state.snapshot) return;
  if (state.linesCtrl) state.linesCtrl.abort();
  const ctrl = new AbortController();
  state.linesCtrl = ctrl;
  const s = state.snapshot;
  const L = s.lpp_m;
  const halfB = s.beam_m / 2;
  const T = s.draft_m;
  const mode = $("modeTeaching").checked ? "teaching" : "engineering";

  // Standard Free!SHIP-density true-cut family: 19 stations, 8 waterlines, 6 buttocks, 2 diagonals
  const stFracs = [0.005, 0.025, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.975, 0.995];
  const wlFracs = [0.04, 0.15, 0.30, 0.45, 0.60, 0.75, 0.90, 0.995];
  const btFracs = [0.08, 0.22, 0.38, 0.55, 0.72, 0.88];
  const dgFracs = [0.35, 0.65];

  const planes = [
    ...stFracs.map((f) => `station@${(L * f).toFixed(3)}`),
    ...wlFracs.map((f) => `waterline@${(T * f).toFixed(3)}`),
    ...btFracs.map((f) => `buttock@${(halfB * f).toFixed(3)}`),
    ...dgFracs.map((f) => `diagonal@${(T * f).toFixed(3)}@45`),
  ].join(",");

  try {
    const doc = await api(
      `/api/hull/${encodeURIComponent(state.hullId)}/lines?planes=${encodeURIComponent(planes)}&mirror=1&mode=${mode}`,
      ctrl.signal
    );
    state.linesGroups = doc.groups;
    drawLines(doc.groups, s);
    showLines3d(doc.groups);
    refreshCurvatureComb();
    if (doc.teaching && $("teachingBox").hidden) renderTeaching(doc, "型线剖切");
  } catch (err) {
    if (err.name !== "AbortError" && !err.isRefusal) throw err;
  }
}

async function refreshModelList() {
  const doc = await api("/api/models");
  const select = $("modelSelect");
  const ids = doc.models.map((m) => m.model_id);
  $("modelPicker").hidden = ids.length === 0;
  select.innerHTML = `<option value="">多片模型（直视）</option>` + ids
    .map((id) => {
      const m = doc.models.find((x) => x.model_id === id);
      return `<option value="${id}">${id}（${m.patch_count ?? "?"} 片）</option>`;
    })
    .join("");
  if (state.modelId && ids.includes(state.modelId)) select.value = state.modelId;
}

async function refreshHullList(keep) {
  const doc = await api("/api/hulls");
  const select = $("hullSelect");
  const current = keep && state.hullId ? state.hullId : doc.hull_ids[0] || "";
  select.innerHTML = doc.hull_ids.length
    ? doc.hull_ids.map((id) => `<option value="${id}">${id}</option>`).join("")
    : `<option value="">（登记一条船后出现在这里）</option>`;
  if (current && doc.hull_ids.includes(current)) select.value = current;
  state.hullId = select.value || "";
  await refreshModelList();
  if (state.modelId) return;   // model view: refresh lists only, keep the stage
  if (state.hullId) {
    await refreshHull();
  } else {
    state.snapshot = null;
    state.linesGroups = null;
    state.stabilityDoc = null;
    state.kgM = null;
    state.selectedCurve = null;
    state.subdivNet = null;
    disposeCurvatureComb();
    updateLinkedCurveBar();
    renderVesselDims(null);
    $("hydroTable").innerHTML = "";
    $("trimTable").innerHTML = "";
    renderStability(null);
    $("hudAttitude").textContent = "";
    $("viewportTitle").textContent = "三维船体视口";
    setHullPanelsVisible(true);   // exiting model view on an EMPTY ledger
    clearUnfoldCard();
    disposeObject(state.hullGroup);
    disposeObject(state.hullWire);
    disposeObject(state.highlight3dGroup);
    state.hullGroup = null;
    state.hullWire = null;
    state.highlight3dGroup = null;
    const canvas = $("linesCanvas");
    canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  }
}

/* ------------------------------------------------------------------ */
/* Single-file 3D snapshot export (opens completely offline)          */
async function exportSnapshot() {
  if (!state.mesh || state.modelId) return;   // model view has no snapshot
  const three = await (await fetch("/static/three.min.js")).text();
  const meshJson = JSON.stringify(state.mesh);
  const linesJson = JSON.stringify(state.linesGroups || {});
  const draft = state.draft ?? state.snapshot.draft_m;
  const trim = state.trim || 0;
  const tSlope = Math.tan((trim * Math.PI) / 180);
  const html = `<!DOCTYPE html><html lang="zh-CN"><head>
<meta charset="utf-8"><title>OpenHull 3D 快照 - ${state.hullId}</title>
<style>body{margin:0;background:#090b10;color:#eef2f8;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;overflow:hidden}
#tag{position:fixed;left:14px;top:12px;padding:6px 12px;background:rgba(17,20,28,.82);border:1px solid rgba(255,255,255,.12);border-radius:6px;font-size:12.5px;font-variant-numeric:tabular-nums}</style></head><body>
<div id="tag">OpenHull 单文件快照 · 船号 ${state.hullId} · 吃水 ${draft.toFixed(2)} m · 纵倾 ${fmtTrim(trim)} · 左键旋转 / 右键平移 / 滚轮缩放</div>
<canvas id="c" style="width:100vw;height:100vh;display:block;touch-action:none"></canvas>
<script>${three}<\/script>
<script>
const MESH = ${meshJson};
const LINES = ${linesJson};
const canvas = document.getElementById("c");
const renderer = new THREE.WebGLRenderer({canvas, antialias:true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
// same exposure as the live viewport (see init3d): measured on the hull,
// not on the frame
renderer.toneMappingExposure = 1.15;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
const resize = () => { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth/innerHeight; camera.updateProjectionMatrix(); };
const scene = new THREE.Scene(); scene.background = new THREE.Color(0x0a0a0a);
// Environment: the SAME continuous sky-to-water gradient dome the live
// viewport uses.  This snapshot file used to ship the old narrow-strip
// studio (two 5-high strips) with exposure 1.04, so the exported file
// opened as a black cut-out while the on-screen ship looked right - the
// export silently diverged whenever the live lighting was improved.
try {
  const pm = new THREE.PMREMGenerator(renderer); pm.compileEquirectangularShader();
  const es = new THREE.Scene(); es.background = new THREE.Color(0x0c0c0c);
  const gc = document.createElement("canvas"); gc.width = 32; gc.height = 256;
  const gx = gc.getContext("2d");
  const sg = gx.createLinearGradient(0, 0, 0, 256);
  sg.addColorStop(0.0, "#dfe3e8"); sg.addColorStop(0.34, "#9aa0a6");
  sg.addColorStop(0.52, "#5e6266"); sg.addColorStop(0.62, "#3a3d40");
  sg.addColorStop(1.0, "#1c1e20");
  gx.fillStyle = sg; gx.fillRect(0, 0, 32, 256);
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(50, 32, 24),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(gc), side: THREE.BackSide })
  );
  es.add(dome);
  const kp = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 22),
    new THREE.MeshBasicMaterial({ color: 0xf2f2f2, side: THREE.DoubleSide })
  );
  kp.position.set(0, 30, 10); kp.lookAt(0, 0, 0); es.add(kp);
  scene.environment = pm.fromScene(es, 0.03).texture; pm.dispose();
} catch(_) {}
const camera = new THREE.PerspectiveCamera(42, innerWidth/innerHeight, 0.5, 30000);
camera.up = new THREE.Vector3(0,0,1);
addEventListener("resize", resize); resize();
const xs = MESH.vertices.map(v=>v[0]), ys = MESH.vertices.map(v=>v[1]), zs = MESH.vertices.map(v=>v[2]);
let cx=(Math.min(...xs)+Math.max(...xs))/2, cy=(Math.min(...ys)+Math.max(...ys))/2, cz=(Math.min(...zs)+Math.max(...zs))/2;
const span=Math.max(Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys),10);
// Ambient + three-point rig mirroring the live viewport (same intensities).
scene.add(new THREE.HemisphereLight(0xf2f2f2, 0x6e6e6e, 0.85));
const sun = new THREE.DirectionalLight(0xf4f4f4, 0.85);
sun.position.set(cx+span*0.56, cy-span*0.72, cz+span*0.44);
sun.target.position.set(cx,cy,cz); sun.castShadow=true; sun.shadow.mapSize.set(2048,2048);
const sr = span*0.72; sun.shadow.camera.left=-sr; sun.shadow.camera.right=sr; sun.shadow.camera.top=sr; sun.shadow.camera.bottom=-sr;
sun.shadow.camera.near=span*0.1; sun.shadow.camera.far=span*3.5; sun.shadow.bias=-0.0003;
scene.add(sun); scene.add(sun.target);
const fill = new THREE.DirectionalLight(0xc4c4c4, 0.55); fill.position.set(cx-span*0.65, cy+span*0.70, cz+span*0.36); scene.add(fill);
const rim = new THREE.DirectionalLight(0xb0b0b0, 0.80); rim.position.set(cx-span*0.4, cy+span*0.9, cz-span*0.15); scene.add(rim);
const posA = new THREE.Float32BufferAttribute(MESH.vertices.flatMap(v=>v), 3);
const fg = MESH.face_groups;
const shF = []; const clF = [];
if (fg && (fg.skin || fg.mirror)) {
  if (fg.skin) for (let i=fg.skin[0];i<fg.skin[1];i++) shF.push(MESH.faces[i]);
  if (fg.mirror) for (let i=fg.mirror[0];i<fg.mirror[1];i++) shF.push(MESH.faces[i]);
  for (const k of ["transom","stem","baseline"]) if (fg[k]) for (let i=fg[k][0];i<fg[k][1];i++) clF.push(MESH.faces[i]);
} else { for (const f of MESH.faces) shF.push(f); }
const mkG = (fl, flip) => { const gg = new THREE.BufferGeometry(); gg.setAttribute("position", posA); gg.setIndex(fl.flatMap(f=>flip?[f[0],f[2],f[1]]:[f[0],f[1],f[2]])); gg.computeVertexNormals(); return gg; };
const outMat = new THREE.MeshPhysicalMaterial({color:0xc8c8c8,metalness:0.0,roughness:0.58,clearcoat:0.08,clearcoatRoughness:0.50,envMapIntensity:1.0,side:THREE.FrontSide,polygonOffset:true,polygonOffsetFactor:2,polygonOffsetUnits:2});
const inMat = new THREE.MeshStandardMaterial({color:0x4a4a4a,metalness:0.08,roughness:0.78,envMapIntensity:0.35,side:THREE.FrontSide,polygonOffset:true,polygonOffsetFactor:2,polygonOffsetUnits:2});
const shOutG = mkG(shF, false);
const mOut = new THREE.Mesh(shOutG, outMat); mOut.castShadow=true; mOut.receiveShadow=true; scene.add(mOut);
const mIn = new THREE.Mesh(mkG(shF, true), inMat); mIn.castShadow=true; mIn.receiveShadow=true; scene.add(mIn);
if (clF.length) {
  const cMat = new THREE.MeshStandardMaterial({color:0x8a8a8a,metalness:0.20,roughness:0.48,envMapIntensity:0.85,side:THREE.FrontSide,polygonOffset:true,polygonOffsetFactor:2,polygonOffsetUnits:2});
  const cmOut = new THREE.Mesh(mkG(clF,false), cMat); cmOut.castShadow=true; cmOut.receiveShadow=true; scene.add(cmOut);
  const cmIn = new THREE.Mesh(mkG(clF,true), inMat); cmIn.castShadow=true; cmIn.receiveShadow=true; scene.add(cmIn);
}
scene.add(new THREE.LineSegments(new THREE.EdgesGeometry(shOutG, 32), new THREE.LineBasicMaterial({color:0xd0d0d0,transparent:true,opacity:0.42})));
const lmats = {stations:new THREE.LineBasicMaterial({color:0x60a5fa,transparent:true,opacity:.78}),waterlines:new THREE.LineBasicMaterial({color:0x34d399,transparent:true,opacity:.85}),buttocks:new THREE.LineBasicMaterial({color:0xfbbf24,transparent:true,opacity:.76}),diagonals:new THREE.LineBasicMaterial({color:0xc084fc,transparent:true,opacity:.68})};
for (const k of ["stations","waterlines","buttocks","diagonals"]) {
  for (const c of (LINES[k]||[])) {
    if (!c.points||c.points.length<2) continue;
    const lg = new THREE.BufferGeometry();
    lg.setAttribute("position", new THREE.Float32BufferAttribute(c.points.flatMap(p=>p), 3));
    scene.add(c.closed ? new THREE.LineLoop(lg, lmats[k]) : new THREE.Line(lg, lmats[k]));
  }
}
const flZ = Math.min(0, Math.min(...zs));
const grid = new THREE.GridHelper(span*1.45, 24, 0x20293b, 0x131823);
grid.rotation.x = Math.PI/2; grid.position.set(cx, 0, flZ); scene.add(grid);
const sfl = new THREE.Mesh(new THREE.PlaneGeometry(span*1.45,span*1.45), new THREE.ShadowMaterial({opacity:0.48}));
sfl.position.set(cx,0,flZ+0.02); sfl.receiveShadow=true; scene.add(sfl);
let yaw=-0.78, pitch=0.28, dist=span*1.32, mode=null, lx=0, ly=0;
canvas.addEventListener("contextmenu",e=>e.preventDefault());
canvas.addEventListener("pointerdown",e=>{mode=(e.button===2||e.button===1||e.shiftKey)?"pan":"orbit";lx=e.clientX;ly=e.clientY;try{canvas.setPointerCapture(e.pointerId);}catch(_){}});
addEventListener("pointerup",()=>mode=null);
addEventListener("pointermove",e=>{if(!mode)return;const dx=e.clientX-lx,dy=e.clientY-ly;lx=e.clientX;ly=e.clientY;
  if(mode==="orbit"){yaw-=dx*0.0075;pitch=Math.max(-1.45,Math.min(1.54,pitch+dy*0.0065));}
  else{camera.updateMatrixWorld();const rt=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0).normalize();const up=new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1).normalize();const s=dist*0.0016;cx+=(-rt.x*dx+up.x*dy)*s;cy+=(-rt.y*dx+up.y*dy)*s;cz+=(-rt.z*dx+up.z*dy)*s;}});
canvas.addEventListener("wheel",e=>{const st=e.deltaMode===1?e.deltaY*28:e.deltaY;dist=Math.max(2,Math.min(span*6,dist*Math.exp(st*0.0016)));e.preventDefault();},{passive:false});
const pg = new THREE.PlaneGeometry(span*1.14, span*0.42);
const water = new THREE.Mesh(pg, new THREE.MeshBasicMaterial({color:0xaaaaaa,transparent:true,opacity:0.12,side:THREE.DoubleSide,depthWrite:false}));
const wframe = new THREE.LineSegments(new THREE.EdgesGeometry(pg), new THREE.LineBasicMaterial({color:0xd0d0d0,transparent:true,opacity:0.52}));
const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,0,1), new THREE.Vector3(${(-tSlope).toFixed(8)},0,1).normalize());
water.quaternion.copy(q); water.position.set(cx,0,${draft.toFixed(3)});
wframe.quaternion.copy(q); wframe.position.set(cx,0,${draft.toFixed(3)});
scene.add(water); scene.add(wframe);
(function tick(){requestAnimationFrame(tick);
  const r=Math.max(dist,1);
  camera.position.set(cx+r*Math.cos(pitch)*Math.cos(yaw),cy+r*Math.cos(pitch)*Math.sin(yaw),cz+r*Math.sin(pitch));
  camera.lookAt(cx,cy,cz); renderer.render(scene,camera);})();
<\/script></body></html>`;
  const blob = new Blob([html], { type: "text/html" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `openhull_3d_${state.hullId}.html`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ------------------------------------------------------------------ */
/* Live sync & debounced slider handlers                              */
function initLiveSync() {
  const source = new EventSource("/events");
  source.onmessage = () => refreshHullList(true);
}

function scheduleDraft() {
  if (!state.hullId || state.modelId) return;
  const slider = $("draftSlider");
  syncRangeTrack(slider);
  const draft = Number(slider.value) / 1000;
  $("draftLabel").textContent = `${draft.toFixed(2)} m`;
  state.draft = draft;
  updateHudAttitude();
  showWater(draft, state.trim, state.heel);
  drawLinesOverlay();
  markMissionDone("hydrostatics");
  clearTimeout(state.draftTimer);
  state.draftTimer = setTimeout(() => {
    Promise.allSettled([refreshHydro(false), refreshTrim(), refreshStability(false)]);
  }, 90);
}

function scheduleAttitude(sliderId, timerKey) {
  if (!state.hullId || !state.snapshot || state.modelId) return;
  syncRangeTrack($(sliderId));
  const draft = Number($("draftSlider").value) / 1000;
  const trim = Number($("trimSlider").value) / 10;
  const heel = Number($("heelSlider").value) / 10;
  $("trimLabel").textContent = fmtTrim(trim)
    + (Math.abs(heel) > 1e-9 ? ` / ${heel > 0 ? "+" : ""}${heel.toFixed(1)}°` : "");
  state.trim = trim;
  state.heel = heel;
  updateHudAttitude();
  showWater(draft, trim, heel);
  drawLinesOverlay();
  if (state.stabilityDoc) drawGzCurve(state.stabilityDoc);
  markMissionDone("hydrostatics");
  clearTimeout(state[timerKey]);
  state[timerKey] = setTimeout(() => refreshTrim(), 90);
}

const scheduleTrim = () => scheduleAttitude("trimSlider", "trimTimer");
const scheduleHeel = () => scheduleAttitude("heelSlider", "heelTimer");

async function init() {
  init3d();
  initLinesInteraction();
  syncRangeTrack($("draftSlider"));
  syncRangeTrack($("trimSlider"));
  syncRangeTrack($("heelSlider"));

  if (typeof ResizeObserver === "function") {
    new ResizeObserver(() => {
      if (state.linesGroups && state.snapshot) {
        drawLines(state.linesGroups, state.snapshot);
      }
    }).observe($("linesCanvas").parentElement);
  }
  window.addEventListener("resize", () => {
    if (state.linesGroups && state.snapshot) drawLines(state.linesGroups, state.snapshot);
    if (state.unfoldDoc) drawUnfold(state.unfoldDoc);
    if (state.stabilityDoc) drawGzCurve(state.stabilityDoc);
  });

  document.querySelectorAll(".tool-btn[data-tool]").forEach((btn) => {
    btn.addEventListener("click", () => setPointerTool(btn.dataset.tool));
  });

  document.querySelectorAll(".view-btn[data-cam]").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyCamPreset(btn.dataset.cam);
      markMissionDone("dimensions");
    });
  });

  $("reset3dBtn").addEventListener("click", () => applyCamPreset("iso"));
  $("resetLinesBtn").addEventListener("click", resetLinesView);

  $("surfaceLinesBtn").addEventListener("click", () => {
    state.showSurfaceLines = !state.showSurfaceLines;
    const btn = $("surfaceLinesBtn");
    btn.setAttribute("aria-pressed", String(state.showSurfaceLines));
    btn.classList.toggle("is-active", state.showSurfaceLines);
    if (state.lines3dGroup) state.lines3dGroup.visible = state.showSurfaceLines;
  });

  $("xrayBtn").addEventListener("click", () => {
    state.xrayHull = !state.xrayHull;
    const btn = $("xrayBtn");
    btn.setAttribute("aria-pressed", String(state.xrayHull));
    btn.classList.toggle("is-active", state.xrayHull);
    updateHullSurfaceStyle();
  });

  $("wireframeBtn").addEventListener("click", () => {
    state.showWireframe = !state.showWireframe;
    const btn = $("wireframeBtn");
    btn.setAttribute("aria-pressed", String(state.showWireframe));
    btn.classList.toggle("is-active", state.showWireframe);
    if (state.hullWire) state.hullWire.visible = state.showWireframe;
  });

  $("fairnessBtn")?.addEventListener("click", () => {
    state.showFairness = !state.showFairness;
    const btn = $("fairnessBtn");
    btn.setAttribute("aria-pressed", String(state.showFairness));
    btn.classList.toggle("is-active", state.showFairness);
    updateHullSurfaceStyle();
  });

  $("curvatureCombBtn")?.addEventListener("click", () => {
    state.showCurvatureComb = !state.showCurvatureComb;
    const btn = $("curvatureCombBtn");
    btn.setAttribute("aria-pressed", String(state.showCurvatureComb));
    btn.classList.toggle("is-active", state.showCurvatureComb);
    if (state.showCurvatureComb) {
      refreshCurvatureComb();
    } else {
      disposeCurvatureComb();
      if (state.linesGroups && state.snapshot) drawLines(state.linesGroups, state.snapshot);
    }
  });

  $("subdivCageBtn")?.addEventListener("click", () => {
    state.showSubdivCage = !state.showSubdivCage;
    const btn = $("subdivCageBtn");
    btn.setAttribute("aria-pressed", String(state.showSubdivCage));
    btn.classList.toggle("is-active", state.showSubdivCage);
    updateHullSurfaceStyle();
  });

  $("importHullBtn")?.addEventListener("click", () => $("importFileInput")?.click());
  $("importFileInput")?.addEventListener("change", handleImportFileChange);
  $("newHullBtn")?.addEventListener("click", () => {
    const modal = $("newHullModal");
    if (modal) modal.hidden = false;
  });
  $("tmplCancelBtn")?.addEventListener("click", () => {
    const modal = $("newHullModal");
    if (modal) modal.hidden = true;
  });
  $("tmplCreateBtn")?.addEventListener("click", handleCreateTemplateHull);

  $("exportPdfBtn")?.addEventListener("click", () => exportCadOrCfdFile("pdf"));
  $("exportDxfBtn")?.addEventListener("click", () => exportCadOrCfdFile("dxf"));
  $("exportSvgBtn")?.addEventListener("click", () => exportCadOrCfdFile("svg"));
  $("exportStlBtn")?.addEventListener("click", () => exportCadOrCfdFile("stl"));

  $("subdivVertSelect")?.addEventListener("change", () => {
    selectSubdivVertex(Number($("subdivVertSelect").value || 0));
  });
  $("subdivApplyBtn")?.addEventListener("click", handleSubdivVertexApply);
  $("subdivCreaseBtn")?.addEventListener("click", handleSubdivCreaseToggle);

  $("hullSelect").addEventListener("change", async () => {
    state.hullId = $("hullSelect").value;
    clearError();
    await refreshHull();
  });
  $("modelSelect").addEventListener("change", async () => {
    const id = $("modelSelect").value;
    clearError();
    if (id) {
      await showModel(id);
    } else {
      // exit model view: restore the hull stage, or the empty state
      // when the ledger carries no ship at all
      disposeObject(state.modelGroup);
      state.modelGroup = null;
      state.modelId = "";
      $("hudAttitude").textContent = "";
      await refreshHullList(false);
    }
  });
  $("unfoldBtn").addEventListener("click", refreshUnfold);
  for (const id of ["unfoldX", "unfoldZ"]) {
    $(id).addEventListener("keydown", (e) => {
      if (e.key === "Enter") refreshUnfold();
    });
  }
  $("draftSlider").addEventListener("input", scheduleDraft);
  $("trimSlider").addEventListener("input", scheduleTrim);
  $("heelSlider").addEventListener("input", scheduleHeel);
  $("kgSlider")?.addEventListener("input", scheduleKg);
  document.querySelectorAll("[data-kg-preset]").forEach((btn) => {
    btn.addEventListener("click", () => applyKgPreset(btn.dataset.kgPreset));
  });
  $("gzCanvas")?.addEventListener("click", (e) => {
    const c = $("gzCanvas");
    if (!c || !state.stabilityDoc) return;
    const rect = c.getBoundingClientRect();
    const padL = 34, padR = 10;
    const iw = Math.max(40, rect.width - padL - padR);
    const phi = Math.max(0, Math.min(80, ((e.clientX - rect.left - padL) / iw) * 80));
    setHeelDeg(Math.min(30, Math.round(phi)));
  });
  $("glossaryFilter")?.addEventListener("input", renderGlossary);
  $("modeTeaching").addEventListener("change", () => {
    loadTeachingPack();
    refreshHydro();
    refreshLines();
    refreshStability(false);
  });
  $("snapshotBtn").addEventListener("click", exportSnapshot);

  await loadTeachingPack();
  await refreshHullList(false);
  initLiveSync();
}

function collectSubdivEdges(net) {
  if (!net || !Array.isArray(net.faces)) return [];
  const creaseSet = new Set(
    (net.crease_edges || []).map((e) => `${Math.min(e[0], e[1])}:${Math.max(e[0], e[1])}`)
  );
  const edgeMap = new Map();
  for (const f of net.faces) {
    for (let k = 0; k < f.length; k++) {
      const a = f[k], b = f[(k + 1) % f.length];
      const u = Math.min(a, b), v = Math.max(a, b);
      const key = `${u}:${v}`;
      if (!edgeMap.has(key)) edgeMap.set(key, { u, v, crease: creaseSet.has(key) });
    }
  }
  return Array.from(edgeMap.values());
}

function renderSubdivCage3d(net, span) {
  if (!state.hullGroup || !net) return;
  if (state.subdivCageGroup) {
    state.hullGroup.remove(state.subdivCageGroup);
    disposeObject(state.subdivCageGroup);
  }
  const cageGroup = new THREE.Group();
  const verts = net.vertices || [];
  const edges = collectSubdivEdges(net);
  const smoothPos = [];
  const creasePos = [];
  for (const e of edges) {
    const va = verts[e.u], vb = verts[e.v];
    if (!va || !vb) continue;
    const dst = e.crease ? creasePos : smoothPos;
    dst.push(va[0], va[1], va[2], vb[0], vb[1], vb[2]);
    if (net.symmetry === "port_starboard") {
      dst.push(va[0], -va[1], va[2], vb[0], -vb[1], vb[2]);
    }
  }
  const addLineSeg = (arr, color, opacity) => {
    if (!arr.length) return;
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
    cageGroup.add(new THREE.LineSegments(
      g,
      new THREE.LineBasicMaterial({ color, transparent: true, opacity })
    ));
  };
  addLineSeg(smoothPos, 0x38bdf8, 0.55);
  addLineSeg(creasePos, 0xf59e0b, 0.92);

  const nodeGeom = new THREE.SphereGeometry(Math.max(0.18, (span || 40) * 0.011), 12, 10);
  const nodes = [];
  for (let i = 0; i < verts.length; i++) {
    const isSel = i === state.selectedSubdivVert;
    const mat = new THREE.MeshBasicMaterial({ color: isSel ? 0xfbbf24 : 0x38bdf8 });
    const sp = new THREE.Mesh(nodeGeom, mat);
    sp.position.set(verts[i][0], verts[i][1], verts[i][2]);
    if (isSel) sp.scale.setScalar(1.45);
    sp.userData.subdivVertId = i;
    cageGroup.add(sp);
    nodes.push(sp);
  }
  cageGroup.visible = Boolean(state.showSubdivCage);
  state.hullGroup.add(cageGroup);
  state.subdivCageGroup = cageGroup;
  state.subdivNodeMeshes = nodes;
}

function selectSubdivVertex(vid) {
  const net = state.subdivNet;
  if (!net || !net.vertices || vid < 0 || vid >= net.vertices.length) return;
  state.selectedSubdivVert = vid;
  const sel = $("subdivVertSelect");
  if (sel) sel.value = String(vid);
  const v = net.vertices[vid];
  if ($("subdivX")) $("subdivX").value = v[0].toFixed(3);
  if ($("subdivY")) $("subdivY").value = v[1].toFixed(3);
  if ($("subdivZ")) $("subdivZ").value = v[2].toFixed(3);
  for (const sp of state.subdivNodeMeshes) {
    const hit = sp.userData?.subdivVertId === vid;
    sp.material.color.setHex(hit ? 0xfbbf24 : 0x38bdf8);
    sp.scale.setScalar(hit ? 1.45 : 1.0);
  }
}

function syncSubdivPanel(net, fairnessArr) {
  const sec = $("subdivSection");
  const btn = $("subdivCageBtn");
  if (!net) {
    if (sec) sec.hidden = true;
    if (btn) btn.hidden = true;
    return;
  }
  if (sec) sec.hidden = false;
  if (btn) btn.hidden = false;
  if (Array.isArray(fairnessArr) && fairnessArr.length && $("subdivFairnessBadge")) {
    const rms = Math.sqrt(fairnessArr.reduce((acc, v) => acc + v * v, 0) / fairnessArr.length);
    $("subdivFairnessBadge").textContent = `高斯角亏 RMS ${rms.toFixed(3)} rad`;
  }
  const sel = $("subdivVertSelect");
  if (sel) {
    sel.innerHTML = (net.vertices || [])
      .map((v, i) => `<option value="${i}">V${i} (${v[0].toFixed(1)}, ${v[1].toFixed(1)}, ${v[2].toFixed(1)})</option>`)
      .join("");
    const safeIdx = Math.min(Math.max(0, state.selectedSubdivVert || 0), Math.max(0, (net.vertices || []).length - 1));
    selectSubdivVertex(safeIdx);
  }
  const edgeSel = $("subdivEdgeSelect");
  if (edgeSel) {
    const edges = collectSubdivEdges(net);
    edgeSel.innerHTML = edges
      .map((e) => `<option value="${e.u}:${e.v}">E(${e.u}-${e.v})${e.crease ? " [折角]" : ""}</option>`)
      .join("");
  }
}

async function handleImportFileChange(e) {
  const file = e.target?.files?.[0];
  if (!file) return;
  try {
    const text = await file.text();
    const doc = await apiPost("/api/import", { filename: file.name, text });
    if (doc.kind === "iges_model" && doc.model_id) {
      await refreshModelList();
      $("modelSelect").value = doc.model_id;
      await showModel(doc.model_id);
    } else if (doc.hull_id) {
      state.modelId = "";
      state.hullId = doc.hull_id;
      await refreshHullList(true);
    }
  } finally {
    e.target.value = "";
  }
}

async function handleCreateTemplateHull() {
  const parent = $("tmplParent")?.value || "subdiv_chine";
  const hullId = ($("tmplHullId")?.value || "").trim();
  const payload = {
    parent,
    hull_id: hullId || undefined,
    lpp_m: Number($("tmplLpp")?.value || 48),
    beam_m: Number($("tmplBeam")?.value || 9.6),
    depth_m: Number($("tmplDepth")?.value || 4.8),
    draft_m: Number($("tmplDraft")?.value || 3.0),
    cb: ($("tmplCb")?.value || "").trim() ? Number($("tmplCb").value) : null,
  };
  const doc = await apiPost("/api/template", payload);
  const modal = $("newHullModal");
  if (modal) modal.hidden = true;
  if (doc.hull_id) {
    state.modelId = "";
    state.hullId = doc.hull_id;
    await refreshHullList(true);
  }
}

async function handleSubdivVertexApply() {
  if (!state.hullId || !state.subdivNet) return;
  const vid = Number($("subdivVertSelect")?.value || 0);
  const xyz = [
    Number($("subdivX")?.value || 0),
    Number($("subdivY")?.value || 0),
    Number($("subdivZ")?.value || 0),
  ];
  await apiPost("/api/subdiv/edit", { hull_id: state.hullId, vertex_id: vid, xyz });
  await refreshHull();
}

async function handleSubdivCreaseToggle() {
  if (!state.hullId || !state.subdivNet) return;
  const val = $("subdivEdgeSelect")?.value || "";
  const parts = val.split(":");
  if (parts.length !== 2) return;
  await apiPost("/api/subdiv/edit", {
    hull_id: state.hullId,
    toggle_crease: [Number(parts[0]), Number(parts[1])],
  });
  await refreshHull();
}

async function exportCadOrCfdFile(fmt) {
  if (!state.hullId || state.modelId) return;
  const url = `/api/hull/${encodeURIComponent(state.hullId)}/export/${encodeURIComponent(fmt)}`;
  const res = await fetch(url);
  if (!res.ok) {
    const doc = await res.json().catch(() => ({}));
    const e = doc.error || {};
    showError(`拒绝：${e.field || fmt} = ${e.value ?? "?"}\n允许范围：${e.allowed || "?"}\n理由：${e.why || res.statusText}`);
    return;
  }
  clearError();
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = fmt === "stl" ? `${state.hullId}.stl` : `${state.hullId}_lines.${fmt}`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {
    URL.revokeObjectURL(a.href);
    a.remove();
  }, 1500);
}

init();
