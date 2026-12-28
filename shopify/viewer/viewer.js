// <soldier-viewer>: turnable 3D soldier with gender, skin tone and held-item options.
// Attributes: gender, skin, held (starting choice); sync (follow the theme's variant picker both ways);
// text-front, text-top, text-back (starting text on the base; default is the original's), fixed-text (no text fields);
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
const PLACES = { front: 'Front', top: 'Top', back: 'Back' };
const LOOK = { front: [0, 1.3], top: [0, 0.8], back: [Math.PI, 1.3] }; // camera direction for each line
const { glyphs, kern } = data.font;
// What phones and word processors type in place of plain characters.
const SAME = { '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"', '\u2013': '-', '\u2014': '-', '\u00a0': ' ', '\u2764': '\u2665', '\ufe0f': '' };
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

// --- Lettering: same letters, spacing and sizes as text_shape() in cad/soldier_figure.py ---------------
function layout(text, { em, width }) {
  const placed = [];
  let x = 0, lo = Infinity, hi = -Infinity;
  [...text.trim()].forEach((c, i, all) => {
    if (i) x += glyphs[all[i - 1]][0] + (kern[all[i - 1] + c] || 0);
    const xs = glyphs[c][1].flatMap((poly) => poly[0].filter((_, k) => k % 2 === 0));
    if (!xs.length) return;
    placed.push([c, x]);
    lo = Math.min(lo, x + Math.min(...xs));
    hi = Math.max(hi, x + Math.max(...xs));
  });
  const fit = placed.length ? Math.min(1, width / (((hi - lo) * em) / 1000)) : 1;
  return { placed, fit, mid: (lo + hi) / 2 };
}

function letterGeometry(text, place) {
  const { placed, fit, mid } = layout(text, place);
  if (!placed.length) return null;
  const k = (place.em * fit) / 1000, drop = (data.capHeight / 2) * place.em * fit;
  const shapes = placed.flatMap(([c, x]) => glyphs[c][1].map((rings) => {
    const [outer, ...holes] = rings.map((r) => {
      const pts = [];
      for (let i = 0; i < r.length; i += 2) pts.push(new THREE.Vector2((r[i] + x - mid) * k, r[i + 1] * k - drop));
      return pts;
    });
    const shape = new THREE.Shape(outer);
    shape.holes = holes.map((h) => new THREE.Path(h));
    return shape;
  }));
  const [o, r, u] = [place.at, place.right, place.up].map(([x, y, z]) => new THREE.Vector3(x, z, -y));
  const n = new THREE.Vector3().crossVectors(r, u);
  const g = new THREE.ExtrudeGeometry(shapes, { depth: place.proud + 0.3, bevelEnabled: false });
  return g.applyMatrix4(new THREE.Matrix4().makeBasis(r, u, n).setPosition(o.addScaledVector(n, -0.3)));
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
.text{display:grid;gap:10px}.text legend{margin-bottom:10px}
.text label{display:grid;grid-template-columns:4em minmax(0,1fr);gap:0 10px;min-height:0;padding:0;border:0;box-shadow:none;cursor:text}
.text input{position:static;opacity:1;height:48px;padding:0 14px;border:1px solid color-mix(in srgb,currentColor 35%,transparent);border-radius:0;
  background:transparent;color:inherit;font:inherit;font-size:16px;cursor:text}
.text input:hover,.text input:focus{border-color:currentColor}
.note{margin:0;font-size:14px;line-height:1.4;opacity:.8;min-height:1.4em}
.row label:has(:focus-visible),.text input:focus-visible,button:focus-visible,canvas:focus-visible,a:focus-visible{outline:3px solid #1f6fd6;outline-offset:2px}
i{flex:none;width:22px;height:22px;border-radius:50%;border:1px solid #0003}
.other{margin:0;font-size:15px}.other a{color:inherit;text-underline-offset:3px}
[hidden]{display:none!important}
@container (min-width:720px){.wrap{grid-template-columns:minmax(0,3fr) minmax(260px,2fr);gap:40px}.stage{aspect-ratio:1}}
@media (prefers-reduced-motion:reduce){.hint{transition:none}}`;

const FULL = 'That\u2019s as long as this line can be and still print clearly.';
const NOTE = 'Leave a line empty for no writing there.';

const icon = (d) => `<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;

class SoldierViewer extends HTMLElement {
  connectedCallback() {
    if (this.state) return;
    this.state = {};
    for (const [key, { values }] of Object.entries(OPTIONS)) {
      const asked = this.getAttribute(key);
      this.state[key] = asked in values ? asked : Object.keys(values)[0];
    }
    this.shopText = {};
    for (const key of Object.keys(PLACES)) this.shopText[key] = this.clean(this.getAttribute(`text-${key}`) ?? data.texts[key].text, key).text;
    this.text = { ...this.shopText };
    this.carry();
    const root = this.shadowRoot || this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${CSS}</style><div class="wrap"><div class="stage">
      <canvas tabindex="0" role="img"></canvas><p class="hint">Drag to turn</p>
      <div class="tools"><button type="button" data-do="out" aria-label="Zoom out">${icon('M4 10h12')}</button>
      <button type="button" data-do="in" aria-label="Zoom in">${icon('M4 10h12M10 4v12')}</button>
      <button type="button" data-do="reset" aria-label="Reset view">${icon('M4 4v5h5M4.6 9A6.5 6.5 0 1 1 4 12.5')}</button></div></div>
      <form class="opts">${this.hasAttribute('fixed-text') ? '' : `<fieldset class="text"><legend>Writing on the base</legend>
        ${Object.entries(PLACES).map(([key, label]) => `<label><span>${label}</span><input type="text" id="text-${key}" name="${key}" maxlength="40" autocomplete="off" spellcheck="false" enterkeyhint="done" aria-describedby="note"></label>`).join('')}
        <p class="note" id="note" role="status">${NOTE}</p></fieldset>`}${Object.entries(OPTIONS).map(([key, { label, values }]) => `<fieldset><legend>${label}</legend><div class="row">
        ${Object.entries(values).map(([v, text]) => `<label><input type="radio" name="${key}" value="${v}">${key === 'skin' ? `<i style="background:${SKIN[v]}"></i>` : ''}<span>${text}</span></label>`).join('')}
      </div></fieldset>`).join('')}<p class="other" hidden><a></a></p></form></div>`;
    this.$ = (s) => root.querySelector(s);
    this.stop = new AbortController();
    const { signal } = this.stop;
    this.$('form').addEventListener('change', (e) => { if (e.target.type === 'radio') this.set({ [e.target.name]: e.target.value }, true); }, { signal });
    this.$('form').addEventListener('submit', (e) => e.preventDefault(), { signal });
    for (const input of root.querySelectorAll('.text input')) {
      input.value = this.text[input.name];
      input.addEventListener('input', (e) => { if (!e.isComposing) this.write(input); }, { signal });
      input.addEventListener('compositionend', () => this.write(input), { signal });
      input.addEventListener('focus', () => this.show(input.name), { signal });
    }
    this.$('.other a').addEventListener('click', () => {
      try { sessionStorage.setItem('soldier-text', JSON.stringify(this.text)); } catch { /* typed again there */ }
    }, { signal });
    if (this.hasAttribute('sync')) {
      Object.assign(this.state, this.readPicker());
      // On document: the theme replaces its picker's HTML after every choice.
      document.addEventListener('change', (e) => {
        if (e.target.closest?.('variant-selects')) this.set(this.readPicker(), false);
      }, { signal });
      // The theme can swap the product form as well, so make sure the text is in the one being sent.
      for (const type of ['submit', 'pointerdown']) document.addEventListener(type, () => this.order(), { signal, capture: true });
    }
    try {
      this.start(signal);
    } catch (err) {
      console.warn('soldier-viewer:', err);
      this.renderer = null;
      this.$('.tools').hidden = this.$('.hint').hidden = this.$('canvas').hidden = true;
      this.$('.stage').insertAdjacentHTML('beforeend', '<p class="fail">This browser can\u2019t show the 3D view.</p>');
    }
    for (const key of Object.keys(PLACES)) this.letter(key);
    this.set({}, false);
    this.order();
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

  // --- Writing on the base -------------------------------------------------------------------------
  // The part of a line that can be printed, and why anything was left out.
  clean(raw, key) {
    let note = '';
    const chars = [...raw].map((c) => SAME[c] ?? c).join('').replace(/\s/g, ' ').trimStart();
    let text = [...chars].filter((c) => glyphs[c] || !(note = `${c} can\u2019t be printed on the base.`)).join('');
    while (layout(text, data.texts[key]).fit < data.minFit) {
      text = [...text].slice(0, -1).join('');
      note = FULL;
    }
    return { text, note };
  }

  write(input) {
    let { text, note } = this.clean(input.value, input.name);
    // Once a letter didn't fit, nothing more is added at the end, or narrow letters would still slip in.
    const before = this.text[input.name];
    if (this.full === input.name && input.value.startsWith(before) && input.value !== before) {
      [text, note] = [before, FULL];
    }
    this.full = note === FULL ? input.name : null;
    if (text !== input.value) {
      const at = input.selectionStart - (input.value.length - text.length);
      input.value = text;
      input.setSelectionRange(Math.max(at, 0), Math.max(at, 0));
    }
    this.$('.note').textContent = note || NOTE;
    this.text[input.name] = text;
    this.letter(input.name);
    this.show(input.name);
    this.order();
    this.dispatchEvent(new CustomEvent('soldier-change', { bubbles: true, detail: { ...this.state, text: { ...this.text } } }));
  }

  letter(key) {
    if (!this.renderer) return;
    const mesh = this.letters[key];
    mesh.geometry.dispose();
    mesh.geometry = letterGeometry(this.text[key], data.texts[key]) || new THREE.BufferGeometry();
    this.draw();
  }

  // Turn to the line being typed.
  show(key) {
    if (!this.renderer) return;
    this.touched();
    this.aim = 'base';
    this.glide(...LOOK[key], 2.6);
  }

  // Put the text in the product form, so it is on the cart line and the order. All three lines go along once
  // any differs from the shop's standard text, and an empty one says so (Shopify drops empty values).
  order() {
    if (!this.hasAttribute('sync') || this.hasAttribute('fixed-text')) return;
    const form = document.querySelector('product-info product-form form') || document.querySelector('product-form form, form[action*="/cart/add"]');
    if (!form) return;
    form.querySelectorAll('[data-soldier-text]').forEach((el) => el.remove());
    const words = (key) => this.text[key].trim();
    if (Object.keys(PLACES).every((key) => words(key) === this.shopText[key].trim())) return;
    for (const [key, label] of Object.entries(PLACES)) {
      const el = Object.assign(document.createElement('input'), { type: 'hidden', name: `properties[Base ${label.toLowerCase()}]`, value: words(key) || '(no writing)' });
      el.dataset.soldierText = key;
      form.append(el);
    }
  }

  // Text typed on the other soldier's page comes along through the link between them.
  carry() {
    if (this.hasAttribute('fixed-text') || !this.hasAttribute('sync')) return;
    try {
      const kept = JSON.parse(sessionStorage.getItem('soldier-text'));
      sessionStorage.removeItem('soldier-text');
      for (const key of Object.keys(PLACES)) if (typeof kept?.[key] === 'string') this.text[key] = this.clean(kept[key], key).text;
    } catch { /* nothing kept */ }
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
    a.href = (hit ? `${url}?variant=${hit.id}` : url) + (this.id ? `#${this.id}` : ''); // straight to the viewer there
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
      new THREE.MeshStandardMaterial({ color: hex, roughness: { silver: 0.42, black: 0.85 }[name] ?? 0.55, metalness: name === 'silver' ? 0.35 : 0 })]));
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
    this.letters = {};
    for (const key of Object.keys(PLACES)) {
      const mesh = (this.letters[key] = new THREE.Mesh(new THREE.BufferGeometry(), this.materials.black));
      mesh.receiveShadow = true;
      scene.add(mesh);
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
      if (act === 'reset') this.aim = 'face';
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
    // Zooming in moves the aim from the middle toward the face, or the base while someone writes on it.
    const d = THREE.MathUtils.clamp(fit / zoom, controls.minDistance, controls.maxDistance);
    const near = THREE.MathUtils.clamp((fit / d - 1) / 2, 0, 1);
    controls.target.set(0, THREE.MathUtils.lerp(HEIGHT / 2 - 4, this.aim === 'base' ? 4 : 238, near), 0);
    const a = THREE.MathUtils.clamp(polar, controls.minPolarAngle, controls.maxPolarAngle);
    camera.position.setFromSphericalCoords(d, a, azimuth).add(controls.target);
    controls.update();
    this.draw();
  }

  glide(azimuth, polar, zoom) {
    const now = [this.controls.getAzimuthalAngle(), this.controls.getPolarAngle(), this.zoom];
    const turn = Math.atan2(Math.sin(azimuth - now[0]), Math.cos(azimuth - now[0]));
    const run = (this.gliding = {});
    const t0 = performance.now(), time = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 500;
    const step = () => {
      if (this.gliding !== run || !this.renderer) return;
      const t = time ? Math.min((performance.now() - t0) / time, 1) : 1, e = t * t * (3 - 2 * t);
      this.look(now[0] + turn * e, now[1] + (polar - now[1]) * e, now[2] + (zoom - now[2]) * e);
      if (t < 1) requestAnimationFrame(step);
    };
    step();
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
    this.gliding = null;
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
