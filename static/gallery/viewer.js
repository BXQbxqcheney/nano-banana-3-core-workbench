import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { LightStudio } from "./light-studio.js";

const params = new URLSearchParams(window.location.search);
const urls = {
  color: params.get("color"),
  normal: params.get("normal"),
  depth: params.get("depth"),
};
const title = params.get("title") || "感知结果 · 2.5D";
document.querySelector("#title").textContent = title;

const view = document.querySelector("#view");
const loading = document.querySelector("#loading");
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(38, 1, 0.01, 100);
camera.position.set(0.55, 0.35, 4.1);
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
renderer.outputColorSpace = THREE.SRGBColorSpace;
view.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.06;
controls.target.set(0, 0, 0.12);
controls.minDistance = 1.6;
controls.maxDistance = 8;
controls.minAzimuthAngle = -Math.PI * 0.33;
controls.maxAzimuthAngle = Math.PI * 0.33;
controls.minPolarAngle = Math.PI * 0.28;
controls.maxPolarAngle = Math.PI * 0.72;
controls.autoRotateSpeed = 1.1;
controls.zoomSpeed = 0.42;
  if ("zoomToCursor" in controls) controls.zoomToCursor = true;

function zoomBy(factor) {
  const offset = camera.position.clone().sub(controls.target);
  const distance = Math.min(7.2, Math.max(1.8, offset.length() * factor));
  camera.position.copy(controls.target).add(offset.setLength(distance));
  controls.update();
}
document.querySelector("#zoom-in").addEventListener("click", () => zoomBy(0.82));
document.querySelector("#zoom-out").addEventListener("click", () => zoomBy(1.22));
document.querySelector("#zoom-reset").addEventListener("click", () => {
  camera.position.set(0.55, 0.35, 4.1);
  controls.target.set(0, 0, 0.12);
  controls.update();
});

scene.add(new THREE.HemisphereLight(0xbcd6ff, 0x0a0f18, 0.86));
scene.add(new THREE.AmbientLight(0xffffff, 0.38));

const group = new THREE.Group();
scene.add(group);

let modelMesh = null;
let material = null;
let textures = null;
let mode = "color";

const lightStudio = new LightStudio({
  scene,
  camera,
  domElement: renderer.domElement,
  controls,
  getMesh: () => modelMesh,
  container: document.querySelector("#light-panel"),
});

function resize() {
  const width = view.clientWidth;
  const height = view.clientHeight;
  renderer.setSize(width, height, false);
  camera.aspect = width / Math.max(1, height);
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(view);
resize();

function loadTexture(url, srgb) {
  return new Promise((resolve, reject) => {
    new THREE.TextureLoader().load(
      url,
      (tex) => {
        tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
        resolve(tex);
      },
      undefined,
      reject
    );
  });
}

function loadDepth(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(image, 0, 0);
      const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      const values = new Float32Array(canvas.width * canvas.height);
      for (let i = 0; i < values.length; i += 1) values[i] = data[i * 4] / 255;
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

async function build() {
  if (!urls.color || !urls.normal || !urls.depth) throw new Error("缺少 color/normal/depth 参数");
  const [color, normal, depth] = await Promise.all([
    loadTexture(urls.color, true),
    loadTexture(urls.normal, false),
    loadDepth(urls.depth),
  ]);
  const depthTexture = new THREE.CanvasTexture(depth.canvas);
  depthTexture.colorSpace = THREE.NoColorSpace;
  depthTexture.flipY = true;
  textures = { color, normal, depthTexture };

  const geometry = new THREE.PlaneGeometry(2.65, 2.65, 220, 220);
  const position = geometry.attributes.position;
  const uv = geometry.attributes.uv;
  for (let i = 0; i < position.count; i += 1) {
    const u = uv.getX(i);
    const v = uv.getY(i);
    const x = Math.min(depth.width - 1, Math.max(0, Math.round(u * (depth.width - 1))));
    const y = Math.min(depth.height - 1, Math.max(0, Math.round((1 - v) * (depth.height - 1))));
    position.setZ(i, Math.max(0, depth.values[y * depth.width + x] - (depth.background || 0)) * 0.5);
  }
  position.needsUpdate = true;
  geometry.computeVertexNormals();

  material = new THREE.MeshStandardMaterial({
    map: textures.color,
    emissive: 0x1b1b1b,
    emissiveMap: textures.color,
    emissiveIntensity: 0.26,
    roughness: 0.78,
    metalness: 0.03,
    side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.rotation.x = -0.05;
  modelMesh = mesh;
  group.add(mesh);
  applyMode();
  loading.classList.add("hidden");
}

function applyMode() {
  if (!material || !textures) return;
  material.map =
    mode === "normal" ? textures.normal : mode === "depth" ? textures.depthTexture : textures.color;
  material.emissiveMap = material.map;
  material.emissiveIntensity = 0.22;
  material.needsUpdate = true;
}

document.querySelectorAll(".bar [data-mode]").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".bar [data-mode]").forEach((node) => node.classList.remove("active"));
    button.classList.add("active");
    mode = button.dataset.mode;
    applyMode();
  });
});

const rotate = document.querySelector("#rotate");
rotate.addEventListener("click", () => {
  controls.autoRotate = !controls.autoRotate;
  rotate.classList.toggle("active", controls.autoRotate);
});

const lightToggle = document.querySelector("#light-toggle");
const lightPanel = document.querySelector("#light-panel");
lightToggle.addEventListener("click", () => {
  lightPanel.classList.toggle("hidden");
  lightToggle.classList.toggle("active", !lightPanel.classList.contains("hidden"));
});

function animate() {
  controls.update();
  renderer.render(scene, camera);
  requestAnimationFrame(animate);
}

build().catch((error) => {
  loading.textContent = `加载失败：${error.message || error}`;
});
animate();
