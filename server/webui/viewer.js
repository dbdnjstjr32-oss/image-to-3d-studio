/* Three.js interactive GLB viewer (ES module — loaded via importmap). */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

class StudioViewer {
  constructor(container) {
    this.container = container;
    this.autoRotate = true;
    this.wireframe = false;
    this.model = null;

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment =
      pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    this.camera = new THREE.PerspectiveCamera(45, 1, 0.01, 100);
    this.camera.position.set(1.6, 1.1, 1.6);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.autoRotate = this.autoRotate;
    this.controls.autoRotateSpeed = 1.5;

    const grid = new THREE.GridHelper(2, 20, 0x3a4356, 0x262d3b);
    grid.position.y = -0.55;
    this.scene.add(grid);

    const dir = new THREE.DirectionalLight(0xffffff, 1.2);
    dir.position.set(3, 5, 2);
    this.scene.add(dir, new THREE.AmbientLight(0xffffff, 0.25));

    this.loader = new GLTFLoader();
    new ResizeObserver(() => this._resize()).observe(container);
    this._resize();
    this.renderer.setAnimationLoop(() => {
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
    });
  }

  _resize() {
    const w = this.container.clientWidth || 1;
    const h = this.container.clientHeight || 1;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  load(url) {
    return new Promise((resolve, reject) => {
      this.loader.load(url, (gltf) => {
        this.clear();
        this.model = gltf.scene;

        // Normalize: center the model and fit it into the unit grid.
        const box = new THREE.Box3().setFromObject(this.model);
        const size = box.getSize(new THREE.Vector3());
        const center = box.getCenter(new THREE.Vector3());
        const scale = 1.0 / Math.max(size.x, size.y, size.z, 1e-6);
        this.model.scale.setScalar(scale);
        this.model.position.sub(center.multiplyScalar(scale));

        this._applyWireframe();
        this.scene.add(this.model);
        this.controls.target.set(0, 0, 0);
        this.camera.position.set(1.6, 1.1, 1.6);
        resolve();
      }, undefined, reject);
    });
  }

  clear() {
    if (this.model) {
      this.scene.remove(this.model);
      this.model.traverse((o) => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) {
          (Array.isArray(o.material) ? o.material : [o.material])
            .forEach((m) => m.dispose());
        }
      });
      this.model = null;
    }
  }

  _applyWireframe() {
    if (!this.model) return;
    this.model.traverse((o) => {
      if (o.material) {
        (Array.isArray(o.material) ? o.material : [o.material])
          .forEach((m) => { m.wireframe = this.wireframe; });
      }
    });
  }

  toggleWireframe() {
    this.wireframe = !this.wireframe;
    this._applyWireframe();
    return this.wireframe;
  }

  toggleRotate() {
    this.autoRotate = !this.autoRotate;
    this.controls.autoRotate = this.autoRotate;
    return this.autoRotate;
  }
}

window.studioViewer = new StudioViewer(document.getElementById("viewer"));
