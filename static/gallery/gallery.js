import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { LightStudio } from "./light-studio.js";

const state = {
  items: [],
  active: null,
  scene: null,
  camera: null,
  renderer: null,
  controls: null,
  group: null,
  mesh: null,
  material: null,
  textures: null,
  mode: "color",
  normalMap: false,
  wireframe: false,
  cache: new Map(),
};

const els = {
  canvas: document.querySelector("#scene"),
  viewport: document.querySelector("#viewport"),
  loading: document.querySelector("#loading"),
  grid: document.querySelector("#grid"),
  title: document.querySelector("#item-title"),
  source: document.querySelector("#item-source"),
  count: document.querySelector("#sample-count"),
  hudSize: document.querySelector("#hud-size"),
  hudMethod: document.querySelector("#hud-method"),
  normalToggle: document.querySelector("#normal-toggle"),
  wireToggle: document.querySelector("#wire-toggle"),
  rotateToggle: document.querySelector("#rotate-toggle"),
  reset: document.querySelector("#reset"),
};

function initScene() {
  state.scene = new THREE.Scene();
  state.camera = new THREE.PerspectiveCamera(38, 1, 0.01, 100);
  state.camera.position.set(0.55, 0.35, 4.1);

  state.renderer = new THREE.WebGLRenderer({
    canvas: els.canvas,
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  state.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  state.renderer.toneMapping = THREE.ACESFilmicToneMapping;
  state.renderer.toneMappingExposure = 1.05;
  state.renderer.outputColorSpace = THREE.SRGBColorSpace;

  state.controls = new OrbitControls(state.camera, els.canvas);
  state.controls.enableDamping = true;
  state.controls.dampingFactor = 0.06;
  state.controls.target.set(0, 0, 0.12);
  state.controls.minDistance = 1.6;
  state.controls.maxDistance = 8;
  state.controls.minAzimuthAngle = -Math.PI * 0.33;
  state.controls.maxAzimuthAngle = Math.PI * 0.33;
  state.controls.minPolarAngle = Math.PI * 0.28;
  state.controls.maxPolarAngle = Math.PI * 0.72;
  state.controls.autoRotateSpeed = 1.1;

  state.scene.add(new THREE.HemisphereLight(0xbcd6ff, 0x0a0f18, 0.86));
  const ambient = new THREE.AmbientLight(0xffffff, 0.38);
  state.scene.add(ambient);

  state.group = new THREE.Group();
  state.scene.add(state.group);

  state.lightStudio = new LightStudio({
    scene: state.scene,
    camera: state.camera,
    domElement: els.canvas,
    controls: state.controls,
    getMesh: () => state.mesh,
    container: document.querySelector("#light-panel"),
  });

  const resize = () => {
    const width = els.viewport.clientWidth;
    const height = els.viewport.clientHeight;
    state.renderer.setSize(width, height, false);
    state.camera.aspect = width / Math.max(1, height);
    state.camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(els.viewport);
  resize();

  const animate = () => {
    state.controls.update();
    state.renderer.render(state.scene, state.camera);
    requestAnimationFrame(animate);
  };
  animate();
}

function texture(url, srgb) {
  return new Promise((resolve, reject) => {
    new THREE.TextureLoader().load(
      url,
      (tex) => {
        tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.anisotropy = Math.min(8, state.renderer.capabilities.getMaxAnisotropy());
        resolve(tex);
      },
      undefined,
      reject
    );
  });
}

function depthData(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(image, 0, 0);
      const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      const values = new Float32Array(canvas.width * canvas.height);
      for (let i = 0; i < values.length; i += 1) values[i] = pixels[i * 4] / 255;
      const border = [];
      for (let x = 0; x < canvas.width; x += 1) {
        border.push(values[x], values[(canvas.height - 1) * canvas.width + x]);
      }
      for (let y = 0; y < canvas.height; y += 1) {
        border.push(values[y * canvas.width], values[y * canvas.width + canvas.width - 1]);
      }
      border.sort((a, b) => a - b);
      const background = border.length ? border[Math.floor(border.length / 2)] : 0;
      resolve({ width: canvas.width, height: canvas.height, values, background, canvas });
    };
    image.onerror = reject;
    image.src = url;
  });
}

async function assets(item) {
  if (state.cache.has(item.slug)) return state.cache.get(item.slug);
  const base = `/gallery/assets/${item.slug}`;
  const [color, normal, normalDisplay, heatmap, depth] = await Promise.all([
    texture(`${base}/color.png`, true),
    texture(`${base}/normal.png`, false),
    texture(`${base}/normal.png`, true),
    texture(`${base}/heatmap.png`, true),
    depthData(`${base}/depth.png`),
  ]);
  const depthTexture = new THREE.CanvasTexture(depth.canvas);
  depthTexture.colorSpace = THREE.NoColorSpace;
  depthTexture.flipY = true;
  const payload = { color, normal, normalDisplay, heatmap, depth, depthTexture };
  state.cache.set(item.slug, payload);
  return payload;
}

function buildMesh(item, payload) {
  const segments = 220;
  const geometry = new THREE.PlaneGeometry(2.65, 2.65, segments, segments);
  const position = geometry.attributes.position;
  const uv = geometry.attributes.uv;
  const depth = payload.depth;
  const scale = item.depth_scale || 0.5;
  const background = depth.background || 0;
  for (let i = 0; i < position.count; i += 1) {
    const u = uv.getX(i);
    const v = uv.getY(i);
    const x = Math.min(depth.width - 1, Math.max(0, Math.round(u * (depth.width - 1))));
    const y = Math.min(depth.height - 1, Math.max(0, Math.round((1 - v) * (depth.height - 1))));
    position.setZ(i, Math.max(0, depth.values[y * depth.width + x] - background) * scale);
  }
  position.needsUpdate = true;
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();

  state.material = new THREE.MeshStandardMaterial({
    map: payload.color,
    emissive: 0x1b1b1b,
    emissiveMap: payload.color,
    emissiveIntensity: 0.26,
    roughness: 0.78,
    metalness: 0.03,
    side: THREE.DoubleSide,
  });
  state.material.normalScale.set(0.55, 0.55);
  state.mesh = new THREE.Mesh(geometry, state.material);
  state.mesh.rotation.x = -0.05;
  state.group.clear();
  state.group.add(state.mesh);
  applyMode();
}

function applyMode() {
  if (!state.material) return;
  const payload = state.activePayload;
  if (!payload) return;
  state.material.map =
    state.mode === "normal"
      ? payload.normalDisplay
      : state.mode === "heatmap"
      ? payload.heatmap
      : payload.color;
  state.material.normalMap = state.normalMap ? payload.normal : null;
  state.material.emissiveMap = state.material.map;
  state.material.emissiveIntensity = 0.22;
  state.material.wireframe = state.wireframe;
  state.material.needsUpdate = true;
}

async function selectItem(item, card) {
  if (!item) return;
  state.active = item;
  document.querySelectorAll(".card").forEach((node) => node.classList.remove("active"));
  if (card) card.classList.add("active");
  els.title.textContent = item.title;
  els.source.textContent = item.source;
  els.hudSize.textContent = `${item.width} × ${item.height}`;
  els.hudMethod.textContent = (item.normals || "dsine").toUpperCase();
  els.loading.classList.remove("hidden");
  els.loading.textContent = "加载模型…";
  try {
    const payload = await assets(item);
    state.activePayload = payload;
    buildMesh(item, payload);
    els.loading.classList.add("hidden");
    state.controls.target.set(0, 0, 0.12);
    state.controls.update();
  } catch (error) {
    els.loading.textContent = `加载失败：${error.message || error}`;
  }
}

function renderGrid() {
  els.grid.innerHTML = "";
  state.items.forEach((item, index) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "card";
    card.innerHTML = `
      <div class="card-media">
        <img class="main" loading="lazy" src="/gallery/assets/${item.slug}/color.png" alt="${item.title}" />
        <img class="normal" loading="lazy" src="/gallery/assets/${item.slug}/normal.png" alt="normal map" />
        <img class="heatmap" loading="lazy" src="/gallery/assets/${item.slug}/heatmap.png" alt="depth heatmap" />
      </div>
      <div class="card-body">
        <p class="card-title">${item.title}</p>
        <p class="card-source">${item.source}</p>
      </div>`;
    card.addEventListener("click", () => selectItem(item, card));
    els.grid.appendChild(card);
    if (index === 0) setTimeout(() => selectItem(item, card), 0);
  });
  els.count.textContent = `DSINE · ${state.items.length} samples`;
}

function bindControls() {
  state.controls.zoomSpeed = 0.42;
  if ("zoomToCursor" in state.controls) state.controls.zoomToCursor = true;
  const zoomBy = (factor) => {
    const offset = state.camera.position.clone().sub(state.controls.target);
    const distance = Math.min(7.2, Math.max(1.8, offset.length() * factor));
    state.camera.position.copy(state.controls.target).add(offset.setLength(distance));
    state.controls.update();
  };
  const updateZoomLabel = () => {
    const distance = state.camera.position.distanceTo(state.controls.target);
    const value = Math.round((4.1 / Math.max(0.1, distance)) * 100);
    const label = document.querySelector("#zoom-value");
    if (label) label.textContent = `${Math.min(240, Math.max(40, value))}%`;
  };
  document.querySelector("#zoom-in").addEventListener("click", () => zoomBy(0.82));
  document.querySelector("#zoom-out").addEventListener("click", () => zoomBy(1.22));
  document.querySelector("#zoom-reset").addEventListener("click", () => {
    state.camera.position.set(0.55, 0.35, 4.1);
    state.controls.target.set(0, 0, 0.12);
    state.controls.update();
  });
  state.controls.addEventListener("change", updateZoomLabel);
  updateZoomLabel();
  document.querySelectorAll("#mode-buttons button").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll("#mode-buttons button").forEach((node) => node.classList.remove("active"));
      button.classList.add("active");
      state.mode = button.dataset.mode;
      applyMode();
    });
  });
  els.normalToggle.addEventListener("change", () => {
    state.normalMap = els.normalToggle.checked;
    applyMode();
  });
  els.wireToggle.addEventListener("change", () => {
    state.wireframe = els.wireToggle.checked;
    applyMode();
  });
  els.rotateToggle.addEventListener("change", () => {
    state.controls.autoRotate = els.rotateToggle.checked;
  });
  els.reset.addEventListener("click", () => {
    state.camera.position.set(0.55, 0.35, 4.1);
    state.controls.target.set(0, 0, 0.12);
    state.controls.update();
  });
}

async function main() {
  initScene();
  bindControls();
  try {
    const response = await fetch("/gallery/items.json", { cache: "no-store" });
    const data = await response.json();
    state.items = Array.isArray(data.items) ? data.items : [];
    renderGrid();
  } catch (error) {
    els.loading.textContent = `样本加载失败：${error.message || error}`;
  }
}

main();
