import * as THREE from "three";

/**
 * A small interactive light rig: add point/directional lights, toggle them,
 * change color/intensity, drag light gizmos, or click the model to place a
 * point light exactly where the user wants it.
 */
export class LightStudio {
  constructor({ scene, camera, domElement, controls, getMesh, container }) {
    this.scene = scene;
    this.camera = camera;
    this.domElement = domElement;
    this.controls = controls;
    this.getMesh = getMesh;
    this.container = container;
    this.lights = [];
    this.gizmos = [];
    this.rows = new Map();
    this.placement = false;
    this.dragging = null;
    this.down = null;
    this.raycaster = new THREE.Raycaster();
    this.plane = new THREE.Plane();
    this._buildUI();
    this._bindPointer();
    this.reset();
  }

  _buildUI() {
    this.container.innerHTML = `
      <div class="light-actions">
        <button type="button" data-light="point">＋ 点模型放灯</button>
        <button type="button" data-light="directional">＋ 方向光</button>
        <button type="button" data-light="reset">重置</button>
      </div>
      <div class="light-list"></div>
      <p class="light-hint">单击模型放置点光源；拖动场景中的光点可移动光源。</p>
    `;
    this.list = this.container.querySelector(".light-list");
    this.container.querySelector('[data-light="point"]').addEventListener("click", () => this.togglePlacement());
    this.container.querySelector('[data-light="directional"]').addEventListener("click", () => this.addDirectional());
    this.container.querySelector('[data-light="reset"]').addEventListener("click", () => this.reset());
  }

  _bindPointer() {
    this.domElement.addEventListener("pointerdown", (event) => this._down(event), true);
    this.domElement.addEventListener("pointermove", (event) => this._move(event), true);
    this.domElement.addEventListener("pointerup", (event) => this._up(event), true);
  }

  reset() {
    this.lights.forEach((light) => this._removeLight(light, false));
    this.lights = [];
    this.gizmos = [];
    this.rows.clear();
    this.list.innerHTML = "";
    this.addDirectional([2.4, 2.8, 3.2], 0xfff2dc, 2.2);
    this.addDirectional([-2.8, 0.8, 1.8], 0x8fb6ff, 0.8);
    this.addDirectional([0.5, 1.2, -3.2], 0x66ffd9, 0.5);
    this.addDirectional([0, 0.4, 4.0], 0xffffff, 0.8);
  }

  togglePlacement() {
    this.placement = !this.placement;
    this.container.querySelector('[data-light="point"]').classList.toggle("active", this.placement);
    this.domElement.style.cursor = this.placement ? "crosshair" : "";
    this.controls.enabled = !this.placement;
  }

  addDirectional(position = [2.2, 2.2, 3.0], color = 0xffffff, intensity = 1.4) {
    return this._add("directional", position, color, intensity);
  }

  addPoint(position, color = 0xffd9a3, intensity = 2.2) {
    return this._add("point", [position.x, position.y, position.z], color, intensity);
  }

  _add(kind, position, color, intensity) {
    const lightColor = new THREE.Color(color);
    const light =
      kind === "directional"
        ? new THREE.DirectionalLight(lightColor, intensity)
        : new THREE.PointLight(lightColor, intensity, 8, 1.4);
    light.position.set(position[0], position[1], position[2]);
    if (kind === "directional") {
      light.target.position.set(0, 0, 0);
      this.scene.add(light.target);
    }
    this.scene.add(light);

    const gizmo = new THREE.Mesh(
      new THREE.SphereGeometry(kind === "directional" ? 0.07 : 0.085, 18, 12),
      new THREE.MeshBasicMaterial({ color: lightColor })
    );
    gizmo.position.copy(light.position);
    gizmo.userData.lightId = light.id;
    this.scene.add(gizmo);

    const item = { id: light.id, kind, light, gizmo, enabled: true };
    this.lights.push(item);
    this.gizmos.push(gizmo);
    this._addRow(item);
    return item;
  }

  _addRow(item) {
    const row = document.createElement("div");
    row.className = "light-row";
    row.dataset.id = String(item.id);
    row.innerHTML = `
      <label class="light-enabled"><input type="checkbox" checked title="打开/关闭" /></label>
      <span class="light-kind">${item.kind === "directional" ? "方向" : "点光"}</span>
      <input class="light-color" type="color" value="#${item.light.color.getHexString()}" title="颜色" />
      <input class="light-intensity" type="range" min="0" max="6" step="0.1" value="${item.light.intensity}" title="强度" />
      <span class="light-value">${item.light.intensity.toFixed(1)}</span>
      <button class="light-delete" type="button" title="删除">×</button>
    `;
    row.querySelector(".light-enabled input").addEventListener("change", (event) => {
      item.enabled = event.target.checked;
      item.light.visible = item.enabled;
      item.gizmo.visible = item.enabled;
    });
    row.querySelector(".light-color").addEventListener("input", (event) => {
      item.light.color.set(event.target.value);
      item.gizmo.material.color.set(event.target.value);
    });
    row.querySelector(".light-intensity").addEventListener("input", (event) => {
      item.light.intensity = Number(event.target.value);
      row.querySelector(".light-value").textContent = item.light.intensity.toFixed(1);
    });
    row.querySelector(".light-delete").addEventListener("click", () => this._removeLight(item));
    this.rows.set(item.id, row);
    this.list.appendChild(row);
  }

  _removeLight(item, removeFromList = true) {
    this.scene.remove(item.light);
    if (item.light.target) this.scene.remove(item.light.target);
    this.scene.remove(item.gizmo);
    item.gizmo.geometry.dispose();
    item.gizmo.material.dispose();
    this.lights = this.lights.filter((entry) => entry !== item);
    this.gizmos = this.gizmos.filter((entry) => entry !== item.gizmo);
    const row = this.rows.get(item.id);
    if (row) row.remove();
    this.rows.delete(item.id);
    if (removeFromList && !this.lights.length) this.reset();
  }

  _pointer(event) {
    const rect = this.domElement.getBoundingClientRect();
    const vector = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1
    );
    this.raycaster.setFromCamera(vector, this.camera);
  }

  _down(event) {
    this.down = { x: event.clientX, y: event.clientY };
    if (this.placement) return;
    this._pointer(event);
    const hit = this.raycaster.intersectObjects(this.gizmos, false)[0];
    if (!hit) return;
    const item = this.lights.find((entry) => entry.gizmo === hit.object);
    if (!item) return;
    event.stopImmediatePropagation();
    this.dragging = item;
    this.controls.enabled = false;
    this.plane.setFromNormalAndCoplanarPoint(
      this.camera.getWorldDirection(new THREE.Vector3()).negate(),
      item.light.position
    );
  }

  _move(event) {
    if (!this.dragging) return;
    this._pointer(event);
    const point = new THREE.Vector3();
    if (!this.raycaster.ray.intersectPlane(this.plane, point)) return;
    this.dragging.light.position.copy(point);
    this.dragging.gizmo.position.copy(point);
    event.stopImmediatePropagation();
  }

  _up(event) {
    if (this.dragging) {
      this.dragging = null;
      this.controls.enabled = !this.placement;
      return;
    }
    if (!this.placement || !this.down) return;
    const moved = Math.hypot(event.clientX - this.down.x, event.clientY - this.down.y);
    this.down = null;
    if (moved > 6) return;
    const mesh = this.getMesh && this.getMesh();
    if (!mesh) return;
    this._pointer(event);
    const hit = this.raycaster.intersectObject(mesh, false)[0];
    if (!hit) return;
    const normal = hit.face
      ? hit.face.normal.clone().transformDirection(mesh.matrixWorld)
      : new THREE.Vector3(0, 0, 1);
    const point = hit.point.clone().addScaledVector(normal, 0.35);
    this.addPoint(point);
  }
}
