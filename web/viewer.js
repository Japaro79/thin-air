// 3D toolpath viewer. Loaded on demand by app.js so the gallery still works
// when three.js cannot be fetched.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';

const TRAVEL = 0, PRINT = 1, BLOB = 4;

export class Viewer {
  constructor(host, palette) {
    this.host = host;
    this.palette = palette;
    this.path = null;
    this.blobRadius = 1.2;
    this.progress = 1;
    this.running = false;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    host.prepend(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(32, 1, 1, 6000);
    this.camera.position.set(140, 110, 180);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.55;

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(1, 2, 1.5);
    this.scene.add(sun);

    this.lineMaterial = new LineMaterial({ linewidth: 1.5, vertexColors: true });
    this.line = null;
    this.blobs = null;
    this.grid = null;
    this.nozzle = new THREE.Mesh(new THREE.ConeGeometry(1.6, 6, 20), new THREE.MeshBasicMaterial());
    this.nozzle.rotation.x = Math.PI;
    this.nozzle.visible = false;
    this.scene.add(this.nozzle);

    this.applyPalette();
    new ResizeObserver(() => this.resize()).observe(host);
    this.resize();
  }

  setPalette(palette) {
    this.palette = palette;
    this.applyPalette();
    if (this.path) this.setPath(this.path, { blobRadius: this.blobRadius });
  }

  applyPalette() {
    if (this.grid) {
      this.scene.remove(this.grid);
      this.grid.geometry.dispose();
      this.grid.material.dispose();
    }
    this.grid = new THREE.GridHelper(240, 24, this.palette.line, this.palette.line);
    this.scene.add(this.grid);
    this.nozzle.material.color.setStyle(this.palette.accent);
  }

  resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.lineMaterial.resolution.set(w, h);
  }

  setPath(path, { fit = false, blobRadius = 1.2 } = {}) {
    const { n, xyz, kinds, layers } = path;
    this.path = path;
    this.blobRadius = blobRadius;
    const ink = new THREE.Color().setStyle(this.palette.graphite);
    const air = new THREE.Color().setStyle(this.palette.accent);

    // Supported lines are all one colour, so a dense wall would read as a flat silhouette.
    // They are shaded instead: by which way the wall faces a fixed light, and by how far each
    // line sits above, below, outside or inside the average of its own layer (the relief).
    const darkTheme = ink.r + ink.g + ink.b > 1.5;
    const shadow = darkTheme ? ink.clone().multiplyScalar(0.3) : ink.clone();
    const light = darkTheme ? ink.clone().lerp(new THREE.Color(1, 1, 1), 0.3)
      : ink.clone().lerp(new THREE.Color().setStyle(this.palette.surface), 0.72);
    let layerCount = 1;
    for (let i = 0; i < n; i++) if (layers[i] >= layerCount) layerCount = layers[i] + 1;
    const sums = new Float64Array(layerCount * 3);  // per layer: points, height, radius
    for (let i = 0; i < n; i++) {
      if (kinds[i] !== PRINT) continue;
      const o = layers[i] * 3;
      sums[o] += 1;
      sums[o + 1] += xyz[i * 3 + 2];
      sums[o + 2] += Math.hypot(xyz[i * 3], xyz[i * 3 + 1]);
    }
    const reach = new Float32Array(layerCount);  // per layer: farthest from its mean radius
    let heightSpread = 1, radiusSpread = 1;  // at least 1 mm, so a plain wall is not exaggerated
    for (let i = 0; i < n; i++) {
      if (kinds[i] !== PRINT) continue;
      const o = layers[i] * 3;
      heightSpread = Math.max(heightSpread, Math.abs(xyz[i * 3 + 2] - sums[o + 1] / sums[o]));
      const offset = Math.abs(Math.hypot(xyz[i * 3], xyz[i * 3 + 1]) - sums[o + 2] / sums[o]);
      radiusSpread = Math.max(radiusSpread, offset);
      if (offset > reach[layers[i]]) reach[layers[i]] = offset;
    }
    // A layer that sweeps a large share of its own radius is a floor or a skin, not a wall:
    // it faces up, so only its height relief is shaded (no facing, no bulge rings).
    const flat = (layer) => reach[layer] > 0.4 * sums[layer * 3 + 2] / sums[layer * 3];
    const shade = new THREE.Color();
    const shadeOf = (i) => {
      const px = xyz[i * 3], py = xyz[i * 3 + 1], height = xyz[i * 3 + 2];
      const r = Math.hypot(px, py), o = layers[i] * 3;
      const facing = r > 0.01 ? (px * 0.5 - py * 0.866) / r : 0;  // light from the front right
      const lift = (height - sums[o + 1] / sums[o]) / heightSpread;
      const bulge = (r - sums[o + 2] / sums[o]) / radiusSpread;
      const wall = flat(layers[i]) ? 0 : 1;
      const t = Math.min(1, Math.max(0, 0.5 + wall * (0.34 * facing + 0.3 * bulge) + 0.4 * lift));
      return shade.copy(shadow).lerp(light, t);
    };

    let segments = 0, blobCount = 0;
    for (let i = 0; i < n; i++) {
      if (kinds[i] === BLOB) blobCount++;
      else if (i > 0 && kinds[i] !== TRAVEL) segments++;
    }
    const positions = new Float32Array(segments * 6);
    const colors = new Float32Array(segments * 6);
    this.segmentsUpTo = new Uint32Array(n + 1);
    this.blobsUpTo = new Uint32Array(n + 1);
    const box = new THREE.Box3();
    const point = new THREE.Vector3();
    const blobMatrix = new THREE.Matrix4();

    if (this.blobs) {
      this.scene.remove(this.blobs);
      this.blobs.geometry.dispose();
      this.blobs.material.dispose();
      this.blobs = null;
    }
    if (blobCount) {
      this.blobs = new THREE.InstancedMesh(
        new THREE.SphereGeometry(blobRadius, 12, 9),
        new THREE.MeshStandardMaterial({ color: ink, roughness: 0.55 }),
        blobCount,
      );
      this.scene.add(this.blobs);
    }

    let s = 0, b = 0;
    for (let i = 0; i < n; i++) {
      const k = kinds[i];
      const x = xyz[i * 3], y = xyz[i * 3 + 2], z = -xyz[i * 3 + 1];
      if (k === BLOB) {
        blobMatrix.makeTranslation(x, y, z);
        this.blobs.setMatrixAt(b++, blobMatrix);
        box.expandByPoint(point.set(x, y, z));
      } else if (i > 0 && k !== TRAVEL) {
        const o = s * 6, j = (i - 1) * 3;
        positions[o] = xyz[j]; positions[o + 1] = xyz[j + 2]; positions[o + 2] = -xyz[j + 1];
        positions[o + 3] = x; positions[o + 4] = y; positions[o + 5] = z;
        const c = k === PRINT ? shadeOf(i) : air;
        colors[o] = colors[o + 3] = c.r;
        colors[o + 1] = colors[o + 4] = c.g;
        colors[o + 2] = colors[o + 5] = c.b;
        box.expandByPoint(point.set(x, y, z));
        s++;
      }
      this.segmentsUpTo[i + 1] = s;
      this.blobsUpTo[i + 1] = b;
    }

    if (this.line) {
      this.scene.remove(this.line);
      this.line.geometry.dispose();
      this.line = null;
    }
    if (segments) {
      const geometry = new LineSegmentsGeometry();
      geometry.setPositions(positions);
      geometry.setColors(colors);
      this.line = new LineSegments2(geometry, this.lineMaterial);
      this.line.frustumCulled = false;
      this.scene.add(this.line);
    }
    this.total = segments;

    if (fit && !box.isEmpty()) {
      const sphere = box.getBoundingSphere(new THREE.Sphere());
      const distance = sphere.radius / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 1.12;
      const direction = new THREE.Vector3(0.75, 0.5, 1).normalize();
      this.controls.target.copy(sphere.center);
      this.camera.position.copy(sphere.center).addScaledVector(direction, distance);
    }
    this.setProgress(this.progress);
  }

  // f in 0..1 along the print order
  setProgress(f) {
    this.progress = f;
    if (!this.path) return;
    const n = this.path.n;
    const upTo = Math.max(0, Math.min(n, Math.round(f * n)));
    if (this.line) this.line.geometry.instanceCount = this.segmentsUpTo[upTo];
    if (this.blobs) this.blobs.count = this.blobsUpTo[upTo];
    const showNozzle = f < 1 && upTo > 0;
    this.nozzle.visible = showNozzle;
    if (showNozzle) {
      const j = (upTo - 1) * 3;
      this.nozzle.position.set(this.path.xyz[j], this.path.xyz[j + 2] + 3, -this.path.xyz[j + 1]);
    }
  }

  start() {
    if (this.running) return;
    this.running = true;
    const tick = () => {
      if (!this.running) return;
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  stop() {
    this.running = false;
  }
}
