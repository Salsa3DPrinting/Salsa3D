// <soldier-viewer>: turnable 3D soldier with gender, skin tone and held-item options.
// Attributes: gender, skin, held (starting choice); sync (follow the theme's variant picker both ways);
// own-held, other-url, other-variants (link to the product with the other held item).
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';
import data from './geometry.json';

const SKIN = { light: data.colors.skin, dark: data.darkSkin };
const OPTIONS = {
  gender: { label: 'Gender', values: { male: 'Male', female: 'Female' } },
  skin: { label: 'Skin tone', values: { light: 'Light skin tone', dark: 'Dark skin tone' } },
  held: { label: 'Holding', values: { rifle: 'Rifle', 'candy-cane': 'Candy cane' } },
};
// How the shop's variant values read. "Female" contains "male", so these match from the start of the word.
const MATCH = { gender: { male: /^male\b/i, female: /^female\b/i }, skin: { light: /\blight\b/i, dark: /\bdark\b/i } };
const START = { azimuth: -0.6, polar: 1.42 };
const HEIGHT = 304.8;

const bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

function geometry({ p, i }) {
  const q = new Uint16Array(bytes(p).buffer);
  const pos = new Float32Array(q.length);
  for (let k = 0; k < q.length; k += 3) {
    const [x, y, z] = [q[k], q[k + 1], q[k + 2]].map((v) => (v / 65535) * data.span + data.lo);
    pos.set([x, z, -y], k); // model is Z-up with its front toward -Y
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setIndex(new THREE.BufferAttribute(new Uint16Array(bytes(i).buffer), 1));
  return toCreasedNormals(g, 0.15);
}

const CSS = `
:host{display:block;container-type:inline-size;font:inherit;color:inherit}
*{box-sizing:border-box}
.wrap{display:grid;gap:24px}
.stage{position:relative;aspect-ratio:4/5;max-height:80vh;width:100%;border-radius:var(--soldier-radius,0);overflow:hidden;
  background:radial-gradient(circle at 50% 42%,#a9d3ec,#6fb0d8 78%)}
canvas{display:block;width:100%;height:100%;cursor:grab;touch-action:pan-y;outline-offset:-4px}
canvas:active{cursor:grabbing}
.tools{position:absolute;right:12px;top:12px;display:grid;gap:8px}
.tools button{width:44px;height:44px;border:0;border-radius:50%;background:#fff;color:#14213d;cursor:pointer;display:grid;place-items:center}
.tools button:hover{background:#e8f3fa}
.hint{position:absolute;left:16px;bottom:16px;margin:0;font-size:14px;line-height:1.4;color:#10243a;pointer-events:none;transition:opacity .4s}
.used .hint{opacity:0}
.fail{position:absolute;inset:0;margin:0;display:grid;place-items:center;padding:24px;text-align:center;color:#10243a}
.opts{display:grid;gap:20px;align-content:center}
fieldset{border:0;margin:0;padding:0;min-width:0}
legend{padding:0;margin-bottom:8px;font-size:15px;opacity:.8}
.row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
label{position:relative;display:flex;align-items:center;gap:10px;min-height:48px;padding:10px 14px;border:1px solid color-mix(in srgb,currentColor 35%,transparent);
  cursor:pointer;font-size:16px;line-height:1.25}
label:hover{border-color:currentColor}
label:has(:checked){border-color:currentColor;box-shadow:inset 0 0 0 1px currentColor}
input{position:absolute;opacity:0;inset:0;width:100%;height:100%;margin:0;cursor:pointer}
label:has(:focus-visible),button:focus-visible,canvas:focus-visible,a:focus-visible{outline:3px solid #1f6fd6;outline-offset:2px}
i{flex:none;width:22px;height:22px;border-radius:50%;border:1px solid #0003}
.other{margin:0;font-size:15px}.other a{color:inherit;text-underline-offset:3px}
[hidden]{display:none!important}
@container (min-width:720px){.wrap{grid-template-columns:minmax(0,3fr) minmax(260px,2fr);gap:40px}.stage{aspect-ratio:1}}
@media (prefers-reduced-motion:reduce){.hint{transition:none}}`;

const icon = (d) => `<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;

class SoldierViewer extends HTMLElement {
  connectedCallback() {
    if (this.state) return;
    this.state = {};
    for (const [key, { values }] of Object.entries(OPTIONS)) {
      const asked = this.getAttribute(key);
      this.state[key] = asked in values ? asked : Object.keys(values)[0];
    }
    const root = this.shadowRoot || this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${CSS}</style><div class="wrap"><div class="stage">
      <canvas tabindex="0" role="img"></canvas><p class="hint">Drag to turn</p>
      <div class="tools"><button type="button" data-do="out" aria-label="Zoom out">${icon('M4 10h12')}</button>
      <button type="button" data-do="in" aria-label="Zoom in">${icon('M4 10h12M10 4v12')}</button>
      <button type="button" data-do="reset" aria-label="Reset view">${icon('M4 4v5h5M4.6 9A6.5 6.5 0 1 1 4 12.5')}</button></div></div>
      <form class="opts">${Object.entries(OPTIONS).map(([key, { label, values }]) => `<fieldset><legend>${label}</legend><div class="row">
        ${Object.entries(values).map(([v, text]) => `<label><input type="radio" name="${key}" value="${v}">${key === 'skin' ? `<i style="background:${SKIN[v]}"></i>` : ''}<span>${text}</span></label>`).join('')}
      </div></fieldset>`).join('')}<p class="other" hidden><a></a></p></form></div>`;
    this.$ = (s) => root.querySelector(s);
    this.stop = new AbortController();
    const { signal } = this.stop;
    this.$('form').addEventListener('change', (e) => this.set({ [e.target.name]: e.target.value }, true), { signal });
    this.$('form').addEventListener('submit', (e) => e.preventDefault(), { signal });
    if (this.hasAttribute('sync')) {
      Object.assign(this.state, this.readPicker());
      // On document: the theme replaces its picker's HTML after every choice.
      document.addEventListener('change', (e) => {
        if (e.target.closest?.('variant-selects')) this.set(this.readPicker(), false);
      }, { signal });
    }
    try {
      this.start(signal);
    } catch (err) {
      console.warn('soldier-viewer:', err);
      this.renderer = null;
      this.$('.tools').hidden = this.$('.hint').hidden = this.$('canvas').hidden = true;
      this.$('.stage').insertAdjacentHTML('beforeend', '<p class="fail">This browser can\u2019t show the 3D view.</p>');
    }
    this.set({}, false);
  }

  disconnectedCallback() {
    queueMicrotask(() => {
      if (this.isConnected || !this.state) return; // only moved within the page
      this.stop.abort();
      this.resize?.disconnect();
      this.seen?.disconnect();
      cancelAnimationFrame(this.frame);
      this.controls?.dispose();
      this.scene?.traverse((o) => o.geometry?.dispose());
      this.renderer?.dispose();
      this.renderer = this.state = null;
    });
  }

  // --- Options -----------------------------------------------------------------------------------
  set(change, fromViewer) {
    Object.assign(this.state, change);
    const { gender, skin, held } = this.state;
    for (const input of this.shadowRoot.querySelectorAll('input')) input.checked = this.state[input.name] === input.value;
    const text = (k) => OPTIONS[k].values[this.state[k]].toLowerCase();
    this.$('canvas').setAttribute('aria-label', `3D model of a toy soldier: ${text('gender')}, ${text('skin')}, holding a ${text('held')}. Arrow keys turn it.`);
    this.showOther();
    if (this.renderer) {
      for (const name of ['male', 'female']) this.groups[name].visible = name === gender;
      for (const name of ['rifle', 'candy-cane']) this.groups[name].visible = name === held;
      this.materials.skin.color.set(SKIN[skin]);
      this.renderer.shadowMap.needsUpdate = true;
      this.draw();
    }
    if (fromViewer) {
      if (this.hasAttribute('sync')) for (const key of Object.keys(change)) this.writePicker(key);
      this.dispatchEvent(new CustomEvent('soldier-change', { bubbles: true, detail: { ...this.state } }));
    }
  }

  readPicker() {
    const found = {};
    for (const el of document.querySelectorAll('variant-selects select, variant-selects input:checked')) {
      for (const [key, tests] of Object.entries(MATCH)) {
        for (const [value, re] of Object.entries(tests)) if (re.test(el.value)) found[key] = value;
      }
    }
    return found;
  }

  writePicker(key) {
    const re = MATCH[key]?.[this.state[key]];
    if (!re) return;
    for (const el of document.querySelectorAll('variant-selects select, variant-selects input[type=radio]')) {
      if (el.tagName === 'SELECT') {
        const option = [...el.options].find((o) => re.test(o.value));
        if (!option || option.selected) continue;
        el.value = option.value;
        el.dispatchEvent(new Event('change', { bubbles: true }));
        return;
      }
      if (re.test(el.value)) {
        if (!el.checked) el.click();
        return;
      }
    }
  }

  // The rifle and candy cane soldiers are separate products: point to the one being shown.
  showOther() {
    const { gender, skin, held } = this.state;
    const own = this.getAttribute('own-held'), url = this.getAttribute('other-url');
    const p = this.$('.other');
    p.hidden = !own || !url || held === own;
    if (p.hidden) return;
    let variants = [];
    try { variants = JSON.parse(this.getAttribute('other-variants') || '[]'); } catch { /* plain link */ }
    const hit = variants.find((v) => v.options.some((o) => MATCH.gender[gender].test(o)) && v.options.some((o) => MATCH.skin[skin].test(o)));
    const a = this.$('.other a');
    a.href = hit ? `${url}?variant=${hit.id}` : url;
    a.textContent = `Shop the ${OPTIONS.held.values[held].toLowerCase()} soldier`;
  }

  // --- 3D ----------------------------------------------------------------------------------------
  start(signal) {
    const canvas = this.$('canvas'), stage = this.$('.stage');
    const renderer = (this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }));
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.toneMapping = THREE.NeutralToneMapping;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.shadowMap.autoUpdate = false;

    const scene = (this.scene = new THREE.Scene());
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environmentIntensity = 0.55;
    pmrem.dispose();

    // The light follows the camera, so the side being looked at is always lit.
    const rig = (this.rig = new THREE.Group());
    const sun = new THREE.DirectionalLight('#fff6e8', 2.3);
    sun.position.set(-190, 420, 330);
    sun.target.position.set(0, 130, 0);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -200, right: 200, top: 220, bottom: -220, near: 100, far: 1000 });
    sun.shadow.normalBias = 0.6;
    sun.shadow.bias = -0.0004;
    sun.shadow.radius = 3;
    rig.add(sun, sun.target);
    scene.add(rig);

    this.materials = Object.fromEntries(Object.entries(data.colors).map(([name, hex]) => [name,
      new THREE.MeshStandardMaterial({ color: hex, roughness: name === 'silver' ? 0.42 : 0.55, metalness: name === 'silver' ? 0.35 : 0 })]));
    this.groups = {};
    for (const [name, meshes] of Object.entries(data.groups)) {
      const group = (this.groups[name] = new THREE.Group());
      for (const [color, packed] of Object.entries(meshes)) {
        const mesh = new THREE.Mesh(geometry(packed), this.materials[color]);
        mesh.castShadow = mesh.receiveShadow = true;
        group.add(mesh);
      }
      scene.add(group);
    }
    const floor = new THREE.Mesh(new THREE.CircleGeometry(700, 48), new THREE.ShadowMaterial({ opacity: 0.22, color: '#0a2540' }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.2;
    floor.receiveShadow = true;
    scene.add(floor);

    this.camera = new THREE.PerspectiveCamera(24, 1, 50, 5000);
    const controls = (this.controls = new OrbitControls(this.camera, canvas));
    Object.assign(controls, { enablePan: false, enableDamping: false, minPolarAngle: 0.7, maxPolarAngle: 1.56, enableZoom: false });
    canvas.style.touchAction = 'pan-y'; // swiping up and down still scrolls the shop page
    controls.addEventListener('change', () => this.draw());
    // Fingers may pinch and trackpads too; a plain mouse wheel keeps scrolling the page.
    canvas.addEventListener('pointerdown', (e) => { this.touched(); controls.enableZoom = e.pointerType === 'touch'; }, { signal, capture: true });
    canvas.addEventListener('wheel', (e) => { controls.enableZoom = e.ctrlKey || e.metaKey; if (controls.enableZoom) this.touched(); }, { signal, capture: true, passive: true });
    canvas.addEventListener('keydown', (e) => {
      const turn = { ArrowLeft: [-0.2, 0], ArrowRight: [0.2, 0], ArrowUp: [0, -0.12], ArrowDown: [0, 0.12] }[e.key];
      if (!turn) return;
      e.preventDefault();
      this.touched();
      this.look(controls.getAzimuthalAngle() + turn[0], controls.getPolarAngle() + turn[1], this.zoom);
    }, { signal });
    this.$('.tools').addEventListener('click', (e) => {
      const act = e.target.closest('button')?.dataset.do;
      if (!act) return;
      this.touched();
      if (act === 'reset') this.look(START.azimuth, START.polar, 1);
      else this.look(controls.getAzimuthalAngle(), controls.getPolarAngle(), this.zoom * (act === 'in' ? 1.3 : 1 / 1.3));
    }, { signal });

    const size = () => {
      const { clientWidth: w, clientHeight: h } = stage;
      if (!w || !h) return;
      const zoom = this.fit ? this.zoom : 1;
      renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      const half = Math.tan((this.camera.fov * Math.PI) / 360);
      this.fit = Math.max((HEIGHT * 0.57) / half, 140 / (half * this.camera.aspect)) + 60;
      Object.assign(controls, { minDistance: this.fit / 4, maxDistance: this.fit * 1.25 });
      this.look(this.ready ? controls.getAzimuthalAngle() : START.azimuth, this.ready ? controls.getPolarAngle() : START.polar, zoom);
      this.ready = true;
    };
    size();
    this.resize = new ResizeObserver(size);
    this.resize.observe(stage);

    // One slow turn the first time it is seen, so people notice it is 3D.
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches && !this.hasAttribute('still')) {
      this.seen = new IntersectionObserver((entries) => {
        if (!entries.some((en) => en.isIntersecting)) return;
        this.seen.disconnect();
        if (!this.used) this.spin();
      }, { threshold: 0.4 });
      this.seen.observe(stage);
    }
  }

  get zoom() { return this.fit / this.controls.getDistance(); }

  look(azimuth, polar, zoom) {
    const { controls, camera, fit } = this;
    // Zooming in raises the aim from the middle toward the face.
    const d = THREE.MathUtils.clamp(fit / zoom, controls.minDistance, controls.maxDistance);
    const near = THREE.MathUtils.clamp((fit / d - 1) / 2, 0, 1);
    controls.target.set(0, THREE.MathUtils.lerp(HEIGHT / 2 - 4, 238, near), 0);
    const a = THREE.MathUtils.clamp(polar, controls.minPolarAngle, controls.maxPolarAngle);
    camera.position.setFromSphericalCoords(d, a, azimuth).add(controls.target);
    controls.update();
    this.draw();
  }

  spin() {
    const t0 = performance.now(), time = 14000;
    const step = (now) => {
      if (this.used || !this.renderer) return;
      const t = Math.min((now - t0) / time, 1);
      this.look(START.azimuth + (t * t * (3 - 2 * t)) * Math.PI * 2, START.polar, 1);
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  touched() {
    this.used = true;
    this.$('.stage').classList.add('used');
  }

  draw() {
    if (this.frame || !this.renderer) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      if (!this.renderer) return;
      this.rig.rotation.y = this.controls.getAzimuthalAngle();
      this.renderer.shadowMap.needsUpdate = true;
      this.renderer.render(this.scene, this.camera);
    });
  }
}

if (!customElements.get('soldier-viewer')) customElements.define('soldier-viewer', SoldierViewer);
