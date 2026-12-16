// Thin Air front end: gallery with live toolpath thumbnails and the design studio.

const $ = (selector, root = document) => root.querySelector(selector);
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
const darkScheme = matchMedia('(prefers-color-scheme: dark)');
const TRAVEL = 0, PRINT = 1, BLOB = 4;
const BIG_TILES = new Set(['strings', 'pearls']);

const state = {
  catalog: null,
  design: null,
  values: new Map(),      // design id -> slider values
  settings: {},
  printer: ['Generic', 'Generic (no start G-code)'],
  nozzle: 0.4,
  viewer: null,
  thumbs: [],
};

// ------------------------------------------------------------------- data

function palette() {
  const css = getComputedStyle(document.documentElement);
  const read = (name) => css.getPropertyValue(name).trim();
  return { graphite: read('--graphite'), accent: read('--accent'), line: read('--line'), surface: read('--surface') };
}

function decode(buffer) {
  const n = new DataView(buffer).getUint32(0, true);
  return {
    n,
    xyz: new Float32Array(buffer, 4, n * 3),
    kinds: new Uint8Array(buffer, 4 + 12 * n, n),
    layers: new Uint16Array(buffer.slice(4 + 13 * n, 4 + 15 * n)),
  };
}

async function fetchPreview(design, params = {}, settings = {}, signal) {
  const response = await fetch('/api/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ design, params, settings }),
    signal,
  });
  if (!response.ok) throw new Error(`Preview failed (${response.status})`);
  const stats = JSON.parse(response.headers.get('X-Stats'));
  return { path: decode(await response.arrayBuffer()), stats };
}

const defaultPreviews = new Map();
function defaultPreview(id) {
  if (!defaultPreviews.has(id)) defaultPreviews.set(id, fetchPreview(id));
  return defaultPreviews.get(id);
}

const designById = (id) => state.catalog.designs.find((d) => d.id === id);
const familyById = (id) => state.catalog.families.find((f) => f.id === id);
const defaultsOf = (specs) => Object.fromEntries(specs.map((p) => [p.key, p.default]));

function defaultsFor(design) {
  const values = defaultsOf(design.params);
  if (design.draws) values.drawing = structuredClone(design.default_drawing);
  return values;
}

// ------------------------------------------------------------- thumbnails

const SHADE_BANDS = 6;

// Keeps a few thousand segments (whole layers) so a 2D canvas can spin them.
// Supported lines are sorted into shade bands with the same rule as the 3D viewer: which way
// the wall faces a fixed light, and how far the line sits from the average of its own layer.
function thin(path, budget = 4500) {
  const { n, xyz, kinds, layers } = path;
  let printCount = 0, airCount = 0, layerCount = 1;
  for (let i = 0; i < n; i++) {
    if (layers[i] >= layerCount) layerCount = layers[i] + 1;
    if (i === 0) continue;
    if (kinds[i] === PRINT) printCount++;
    else if (kinds[i] !== TRAVEL && kinds[i] !== BLOB) airCount++;
  }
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
  const bandOf = (i) => {
    const x = xyz[i * 3], y = xyz[i * 3 + 1], r = Math.hypot(x, y), o = layers[i] * 3;
    const facing = r > 0.01 ? (x * 0.5 - y * 0.866) / r : 0;
    const lift = (xyz[i * 3 + 2] - sums[o + 1] / sums[o]) / heightSpread;
    const bulge = (r - sums[o + 2] / sums[o]) / radiusSpread;
    const wall = flat(layers[i]) ? 0 : 1;
    const t = Math.min(1, Math.max(0, 0.5 + wall * (0.34 * facing + 0.3 * bulge) + 0.4 * lift));
    return Math.min(SHADE_BANDS - 1, Math.floor(t * SHADE_BANDS));
  };
  const printStep = Math.max(1, Math.ceil(printCount / budget));
  const airStep = Math.max(1, Math.ceil(airCount / budget));
  const print = Array.from({ length: SHADE_BANDS }, () => []), air = [], blobs = [];
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < n; i++) {
    const k = kinds[i];
    if (k === TRAVEL) continue;
    const a = i * 3;
    for (let c = 0; c < 3; c++) {
      if (xyz[a + c] < lo[c]) lo[c] = xyz[a + c];
      if (xyz[a + c] > hi[c]) hi[c] = xyz[a + c];
    }
    if (k === BLOB) {
      blobs.push(xyz[a], xyz[a + 1], xyz[a + 2]);
    } else if (i > 0) {
      if (layers[i] % (k === PRINT ? printStep : airStep) !== 0) continue;
      const target = k === PRINT ? print[bandOf(i)] : air;
      const b = a - 3;
      target.push(xyz[b], xyz[b + 1], xyz[b + 2], xyz[a], xyz[a + 1], xyz[a + 2]);
    }
  }
  const centre = lo.map((v, c) => (v + hi[c]) / 2);
  const radius = Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2 || 1;
  return { print, air, blobs, centre, radius };
}

class Thumb {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.yaw = 0.7;
    this.data = null;
    this.spinning = false;
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  setPath(path) {
    this.data = thin(path);
    this.draw();
  }

  spin(on) {
    if (reduceMotion.matches || this.spinning === on) return;
    this.spinning = on;
    let last = performance.now();
    const tick = (now) => {
      if (!this.spinning) return;
      this.yaw += (now - last) / 1000 * 0.4;
      last = now;
      this.draw();
      requestAnimationFrame(tick);
    };
    if (on) requestAnimationFrame(tick);
  }

  draw() {
    const { canvas, ctx, data } = this;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (!data) return;

    const colours = palette();
    const scale = Math.min(w, h) * 0.43 / data.radius;
    const cosYaw = Math.cos(this.yaw), sinYaw = Math.sin(this.yaw);
    const cosPitch = Math.cos(0.5), sinPitch = Math.sin(0.5);
    const [cx, cy, cz] = data.centre;
    const px = (x, y) => w / 2 + ((x - cx) * cosYaw - (y - cy) * sinYaw) * scale;
    const py = (x, y, z) => h / 2 - ((z - cz) * cosPitch - ((x - cx) * sinYaw + (y - cy) * cosYaw) * sinPitch) * scale;

    const stroke = (segments, colour, alpha, width) => {
      if (!segments.length) return;
      ctx.beginPath();
      for (let i = 0; i < segments.length; i += 6) {
        ctx.moveTo(px(segments[i], segments[i + 1]), py(segments[i], segments[i + 1], segments[i + 2]));
        ctx.lineTo(px(segments[i + 3], segments[i + 4]), py(segments[i + 3], segments[i + 4], segments[i + 5]));
      }
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = colour;
      ctx.lineWidth = width;
      ctx.stroke();
    };
    // mixing towards the surface lightens on a light theme and darkens on a dark one
    ctx.fillStyle = colours.graphite;
    const rgb = /^#(..)(..)(..)$/.exec(ctx.fillStyle);
    const darkTheme = rgb ? rgb.slice(1).reduce((sum, c) => sum + parseInt(c, 16), 0) > 382 : false;
    data.print.forEach((segments, band) => {
      const t = band / (SHADE_BANDS - 1);
      const ink = Math.round(darkTheme ? 30 + 70 * t : 100 - 68 * t);
      stroke(segments, `color-mix(in srgb, ${colours.graphite} ${ink}%, ${colours.surface})`, 0.8, 0.8);
    });
    stroke(data.air, colours.accent, 0.95, 1.1);

    if (data.blobs.length) {
      // painted back to front with a thin outline so each drop stays readable
      const r = Math.max(1.4, 1.25 * scale);
      const drops = [];
      for (let i = 0; i < data.blobs.length; i += 3) {
        const x = data.blobs[i], y = data.blobs[i + 1], z = data.blobs[i + 2];
        drops.push([(x - cx) * sinYaw + (y - cy) * cosYaw, px(x, y), py(x, y, z)]);
      }
      drops.sort((a, b) => a[0] - b[0]);
      ctx.globalAlpha = 1;
      ctx.fillStyle = colours.graphite;
      ctx.strokeStyle = colours.surface;
      ctx.lineWidth = Math.max(0.6, r * 0.22);
      for (const [, x, y] of drops) {
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
  }
}

function liveThumb(canvas, id) {
  const thumb = new Thumb(canvas);
  state.thumbs.push(thumb);
  defaultPreview(id).then(({ path }) => thumb.setPath(path)).catch(() => {});
  return thumb;
}

// ------------------------------------------------------------------- home

function buildHome() {
  const chips = $('#chips'), tiles = $('#tiles');
  const technique = $('#technique');
  const families = [{ id: 'all', name: 'Todos', technique: '' }, ...state.catalog.families];

  const applyFilter = (id) => {
    for (const chip of chips.children) chip.setAttribute('aria-pressed', String(chip.dataset.family === id));
    for (const tile of tiles.children) tile.hidden = id !== 'all' && tile.dataset.family !== id;
    tiles.classList.toggle('filtered', id !== 'all');
    technique.textContent = id === 'all' ? '' : familyById(id).technique;
    requestAnimationFrame(() => state.thumbs.forEach((t) => t.draw()));
  };

  for (const family of families) {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'chip';
    chip.dataset.family = family.id;
    chip.textContent = family.name;
    chip.addEventListener('click', () => applyFilter(family.id));
    chips.append(chip);
  }

  for (const design of state.catalog.designs) {
    const tile = document.createElement('a');
    tile.className = 'tile' + (BIG_TILES.has(design.id) ? ' tile-big' : '');
    tile.href = `#/design/${design.id}`;
    tile.dataset.family = design.family;
    const canvas = document.createElement('canvas');
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `Vista previa de la trayectoria de ${design.name}`);
    const name = document.createElement('span');
    name.className = 'tile-name';
    name.textContent = design.name;
    const family = document.createElement('span');
    family.className = 'tile-family';
    family.textContent = familyById(design.family).name;
    tile.append(canvas, name, family);
    tiles.append(tile);

    const thumb = liveThumb(canvas, design.id);
    tile.addEventListener('pointerenter', () => thumb.spin(true));
    tile.addEventListener('pointerleave', () => thumb.spin(false));
    tile.addEventListener('focus', () => thumb.spin(true));
    tile.addEventListener('blur', () => thumb.spin(false));
  }
  applyFilter('all');

  const heroCanvas = $('#hero-canvas');
  const hero = liveThumb(heroCanvas, heroCanvas.dataset.design);
  new IntersectionObserver(([entry]) => hero.spin(entry.isIntersecting && !$('#home').hidden)).observe(heroCanvas);
}

// ----------------------------------------------------------------- fields

function decimals(step) {
  const text = String(step);
  return text.includes('.') ? text.split('.')[1].length : 0;
}

function formatValue(spec, value) {
  const text = Number(value).toFixed(decimals(spec.step));
  return spec.unit ? `${text} ${spec.unit}` : text;
}

function groupBy(specs) {
  const groups = new Map();
  for (const spec of specs) {
    if (!groups.has(spec.group)) groups.set(spec.group, []);
    groups.get(spec.group).push(spec);
  }
  return groups;
}

function renderSliders(form, specs, values, onChange) {
  form.replaceChildren();
  for (const [title, group] of groupBy(specs)) {
    const fieldset = document.createElement('fieldset');
    fieldset.className = 'group';
    const legend = document.createElement('legend');
    legend.textContent = title;
    const body = document.createElement('div');
    fieldset.append(legend, body);

    for (const spec of group) {
      const field = document.createElement('div');
      field.className = 'field';
      if (spec.choices.length) {
        const label = document.createElement('span');
        label.className = 'field-label';
        label.textContent = spec.label;
        const options = document.createElement('div');
        options.className = 'segmented';
        options.setAttribute('role', 'group');
        options.setAttribute('aria-label', spec.label);
        spec.choices.forEach((choice, index) => {
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = choice;
          button.setAttribute('aria-pressed', String(values[spec.key] === index));
          button.addEventListener('click', () => {
            values[spec.key] = index;
            for (const other of options.children) other.setAttribute('aria-pressed', String(other === button));
            onChange();
          });
          options.append(button);
        });
        field.append(label, options);
      } else {
        const id = `${form.id}-${spec.key}`;
        const head = document.createElement('div');
        head.className = 'field-head';
        const label = document.createElement('label');
        label.htmlFor = id;
        label.textContent = spec.label;
        const output = document.createElement('output');
        output.htmlFor = id;
        output.textContent = formatValue(spec, values[spec.key]);
        head.append(label, output);
        const input = document.createElement('input');
        Object.assign(input, { type: 'range', id, min: spec.min, max: spec.max, step: spec.step });
        input.value = values[spec.key];
        input.addEventListener('input', () => {
          values[spec.key] = Number(input.value);
          output.textContent = formatValue(spec, input.value);
          onChange();
        });
        field.append(head, input);
      }
      if (spec.help) {
        const help = document.createElement('small');
        help.textContent = spec.help;
        field.append(help);
      }
      body.append(field);
    }
    form.append(fieldset);
  }
}

function renderSettings(form, specs, values, onChange) {
  form.replaceChildren();
  for (const [title, group] of groupBy(specs)) {
    const fieldset = document.createElement('fieldset');
    fieldset.className = 'group';
    const legend = document.createElement('legend');
    legend.textContent = title;
    const body = document.createElement('div');
    body.className = 'pair';
    for (const spec of group) {
      const id = `setting-${spec.key}`;
      const field = document.createElement('div');
      field.className = 'field';
      const label = document.createElement('label');
      label.htmlFor = id;
      label.textContent = `${spec.label} (${spec.unit})`;
      const input = document.createElement('input');
      Object.assign(input, { type: 'number', id, min: spec.min, max: spec.max, step: spec.step });
      input.value = values[spec.key];
      input.addEventListener('change', () => {
        const value = Math.min(spec.max, Math.max(spec.min, Number(input.value) || spec.default));
        input.value = value;
        values[spec.key] = value;
        onChange();
      });
      field.append(label, input);
      body.append(field);
    }
    fieldset.append(legend, body);
    form.append(fieldset);
  }
}

// ---------------------------------------------------------------- machine

// The machine is asked for once, on the first visit, and kept in this browser.
const MACHINE_KEY = 'thin-air-machine';
const NOZZLES = [0.4, 0.6, 0.8];
const HEAD_KEYS = ['nozzle_clear', 'block_width', 'nozzle_width', 'cone_height'];
let draftNozzle = 0.4;

function loadMachine() {
  try {
    const saved = JSON.parse(localStorage.getItem(MACHINE_KEY));
    const models = state.catalog.printers[saved?.printer?.[0]];
    if (!models || !(saved.printer[1] in models)) return false;
    state.printer = saved.printer;
    state.nozzle = NOZZLES.includes(saved.nozzle) ? saved.nozzle : 0.4;
    for (const spec of state.catalog.settings) {
      const value = Number(saved.settings?.[spec.key]);
      if (Number.isFinite(value)) state.settings[spec.key] = Math.min(spec.max, Math.max(spec.min, value));
    }
    return true;
  } catch (error) {
    return false;
  }
}

function saveMachine() {
  try {
    localStorage.setItem(MACHINE_KEY, JSON.stringify({ printer: state.printer, nozzle: state.nozzle, settings: state.settings }));
  } catch (error) { /* private mode: the machine just is not remembered */ }
}

function showMachineSummary() {
  $('#machine-summary').textContent = `${state.printer.join(' ')}, boquilla de ${state.nozzle.toLocaleString('es-ES')} mm.`;
}

function fillModels() {
  const brand = $('#brand'), model = $('#model');
  model.replaceChildren(...Object.keys(state.catalog.printers[brand.value]).map((name) => new Option(name, name)));
  if (brand.value === state.printer[0]) model.value = state.printer[1];
}

// Picking a printer whose head is known fills in its sizes; the user can still overwrite them.
function suggestHead() {
  const head = state.catalog.heads[`${$('#brand').value}|${$('#model').value}`];
  $('#head-note').hidden = !head;
  if (head) for (const key of HEAD_KEYS) $(`#head-${key}`).value = head[key];
}

function pickNozzle(size) {
  draftNozzle = size;
  for (const button of $('#nozzle').children) button.setAttribute('aria-pressed', String(Number(button.dataset.size) === size));
}

function openMachine({ first = false } = {}) {
  $('#brand').value = state.printer[0];
  fillModels();
  pickNozzle(state.nozzle);
  for (const key of HEAD_KEYS) $(`#head-${key}`).value = state.settings[key];
  $('#head-note').hidden = !state.catalog.heads[state.printer.join('|')];
  $('#machine-cancel').hidden = first;
  $('#machine').showModal();
}

function wireMachine() {
  const brand = $('#brand');
  brand.replaceChildren(...Object.keys(state.catalog.printers).map((name) => new Option(name, name)));
  brand.addEventListener('change', () => { fillModels(); suggestHead(); });
  $('#model').addEventListener('change', suggestHead);
  for (const size of NOZZLES) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.size = size;
    button.textContent = `${size.toLocaleString('es-ES')} mm`;
    button.addEventListener('click', () => pickNozzle(size));
    $('#nozzle').append(button);
  }
  for (const spec of state.catalog.settings.filter((s) => HEAD_KEYS.includes(s.key))) {
    const field = document.createElement('div');
    field.className = 'field';
    const label = document.createElement('label');
    label.htmlFor = `head-${spec.key}`;
    label.textContent = `${spec.label} (${spec.unit})`;
    const input = document.createElement('input');
    Object.assign(input, { type: 'number', id: `head-${spec.key}`, min: spec.min, max: spec.max, step: spec.step, required: true });
    field.append(label, input);
    $('#head-fields').append(field);
  }
  $('#machine-cancel').addEventListener('click', () => $('#machine').close());
  $('#open-machine').addEventListener('click', () => openMachine());
  $('#edit-machine').addEventListener('click', () => openMachine());
  $('#machine-form').addEventListener('submit', () => {
    state.printer = [brand.value, $('#model').value];
    if (draftNozzle !== state.nozzle) {
      // a new nozzle resets the two values that depend on it
      state.settings.extrusion_width = Math.round(draftNozzle * 1.2 * 20) / 20;
      state.settings.layer_height = draftNozzle / 2;
    }
    state.nozzle = draftNozzle;
    for (const key of HEAD_KEYS) {
      const spec = state.catalog.settings.find((s) => s.key === key);
      const value = Number($(`#head-${key}`).value);
      state.settings[key] = Number.isFinite(value) ? Math.min(spec.max, Math.max(spec.min, value)) : spec.default;
    }
    saveMachine();
    showMachineSummary();
    renderSettings($('#settings'), state.catalog.settings, state.settings, onSettingChange);
    if (state.design && !$('#studio').hidden) requestPreview();
  });
}

function onSettingChange() {
  saveMachine();
  requestPreview();
}

// ------------------------------------------------------------- sketch pad

// The pad edits one period of the nozzle's Z motion as a row of heights: left to right is one
// repeat along the wall, bottom to top is how high the nozzle rides (0 lowest, 1 highest).
const SAMPLES = 48;
const curve = (height) => [Array.from({ length: SAMPLES + 1 }, (_, i) => [i / SAMPLES, height(i / SAMPLES)])];
const ramp = (x, from, to) => Math.min(1, Math.max(0, (x - from) / (to - from)));
const SKETCH_PRESETS = {
  Seno: (x) => 0.5 - 0.5 * Math.cos(2 * Math.PI * x),
  Triángulo: (x) => 1 - Math.abs(2 * x - 1),
  Trapecio: (x) => ramp(x, 0.1, 0.3) - ramp(x, 0.7, 0.9),
  Almena: (x) => (x > 0.25 && x < 0.75 ? 1 : 0),
  Sierra: (x) => x,
  'Sierra inversa': (x) => 1 - x,
  Arcos: (x) => Math.sin(Math.PI * x),
  Festón: (x) => 1 - Math.sin(Math.PI * x),
  Pico: (x) => Math.exp(-(((x - 0.5) / 0.09) ** 2)),
  Gota: (x) => (x < 0.7 ? (x / 0.7) ** 2.5 : 1 - ramp(x, 0.7, 0.85)),
  'Doble pico': (x) => 1 - Math.abs(2 * ((2 * x) % 1) - 1) * (x < 0.5 ? 1 : 0.55) - (x < 0.5 ? 0 : 0.45),
  Escalera: (x) => Math.min(3, Math.floor(x * 4)) / 3,
  Espiga: (x) => (x < 0.5 ? 2 * x : 2 * x - 1),
  Rizo: (x) => 0.5 - 0.3 * Math.cos(2 * Math.PI * x) - 0.2 * Math.cos(6 * Math.PI * x),
  Rebote: (x) => Math.abs(Math.sin(3 * Math.PI * x)) * (1 - 0.75 * x),
  Meandro: (x) => 0.5 + 0.5 * Math.tanh(4 * Math.sin(2 * Math.PI * x)),
};
const sketchHistory = [];
let lastSample = null;

const sketchValues = () => state.values.get(state.design.id);

// Whatever shape the stored drawing has, the pad works on exactly one height per sample.
function sketchHeights() {
  const stroke = sketchValues().drawing[0] ?? [];
  if (stroke.length === SAMPLES + 1) return stroke.map(([, v]) => v);
  return Array(SAMPLES + 1).fill(0.5);
}

function drawSketch() {
  const canvas = $('#sketch-canvas');
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const heights = sketchHeights();
  const pad = 10;
  const y = (v) => h - pad - v * (h - 2 * pad);
  ctx.strokeStyle = palette().accent;
  ctx.lineWidth = 2.5;
  ctx.lineCap = ctx.lineJoin = 'round';
  ctx.beginPath();
  heights.forEach((v, i) => ctx[i ? 'lineTo' : 'moveTo'](i / SAMPLES * w, y(v)));
  ctx.stroke();
  const flat = Math.max(...heights) - Math.min(...heights) < 1e-3;
  $('#sketch-empty').hidden = !flat;
}

function setHeights(heights, { preview = true } = {}) {
  sketchValues().drawing = [heights.map((v, i) => [i / SAMPLES, Number(v.toFixed(4))])];
  drawSketch();
  if (preview) requestPreview();
}

function wireSketch() {
  const canvas = $('#sketch-canvas');
  const sample = (event) => {
    const box = canvas.getBoundingClientRect();
    const pad = 10;
    const clamp = (value) => Math.min(1, Math.max(0, value));
    return [
      Math.round(clamp((event.clientX - box.left) / box.width) * SAMPLES),
      clamp((box.bottom - pad - event.clientY) / (box.height - 2 * pad)),
    ];
  };
  const paint = (event) => {
    const heights = sketchHeights();
    const [index, value] = sample(event);
    const [from, start] = lastSample ?? [index, value];
    const steps = Math.abs(index - from);
    for (let step = 0; step <= steps; step++) {
      const t = steps ? step / steps : 1;
      heights[Math.round(from + (index - from) * t)] = start + (value - start) * t;
    }
    lastSample = [index, value];
    setHeights(heights, { preview: false });
  };
  canvas.addEventListener('pointerdown', (event) => {
    canvas.setPointerCapture(event.pointerId);
    sketchHistory.push(sketchHeights());
    lastSample = null;
    paint(event);
  });
  canvas.addEventListener('pointermove', (event) => { if (lastSample) paint(event); });
  const finish = () => {
    if (!lastSample) return;
    lastSample = null;
    requestPreview();
  };
  canvas.addEventListener('pointerup', finish);
  canvas.addEventListener('pointercancel', finish);
  new ResizeObserver(() => { if (state.design?.draws) drawSketch(); }).observe(canvas);

  const replace = (heights) => {
    sketchHistory.push(sketchHeights());
    setHeights(heights);
  };
  $('#sketch-undo').addEventListener('click', () => { if (sketchHistory.length) setHeights(sketchHistory.pop()); });
  $('#sketch-clear').addEventListener('click', () => replace(Array(SAMPLES + 1).fill(0.5)));
  for (const [name, height] of Object.entries(SKETCH_PRESETS)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'wave';
    const icon = document.createElement('canvas');
    icon.width = 96;
    icon.height = 40;
    icon.setAttribute('aria-hidden', 'true');
    const label = document.createElement('span');
    label.textContent = name;
    button.append(icon, label);
    button.addEventListener('click', () => replace(curve(height)[0].map(([, v]) => v)));
    $('#sketch-presets').append(button);
  }
}

// Each starting wave shows its own shape, two repeats wide, in the current text colour.
function drawWaveIcons() {
  const entries = Object.values(SKETCH_PRESETS);
  document.querySelectorAll('#sketch-presets canvas').forEach((icon, index) => {
    const ctx = icon.getContext('2d');
    const { width: w, height: h } = icon;
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = getComputedStyle(icon.parentElement).color;
    ctx.lineWidth = 2.5;
    ctx.lineJoin = ctx.lineCap = 'round';
    ctx.beginPath();
    for (let i = 0; i <= 96; i++) {
      const v = entries[index]((i / 48) % 1 || (i === 96 ? 0.9999 : 0));
      ctx[i ? 'lineTo' : 'moveTo'](4 + i / 96 * (w - 8), h - 5 - v * (h - 10));
    }
    ctx.stroke();
  });
}

function onParamChange() {
  requestPreview();
}

// ----------------------------------------------------------------- studio

// Memoised: the studio asks for the viewer from two places while it is still loading,
// and two viewers would stack two canvases on top of each other.
let viewerPromise = null;

function ensureViewer() {
  viewerPromise ??= import('/static/viewer.js')
    .then(({ Viewer }) => {
      state.viewer = new Viewer($('#viewport'), palette());
      return state.viewer;
    })
    .catch(() => {
      showMessage('No se ha podido cargar el visor 3D. Necesita conexión a internet la primera vez. Puedes descargar el G-code igualmente.');
      return null;
    });
  return viewerPromise;
}

function showMessage(text) {
  const message = $('#viewport-message');
  message.textContent = text;
  message.hidden = !text;
}

function renderStats(stats) {
  const hours = Math.floor(stats.minutes / 60), minutes = stats.minutes % 60;
  const rows = [
    ['Movimientos', stats.moves.toLocaleString('es-ES')],
    ['En el aire', `${stats.air_moves.toLocaleString('es-ES')} movimientos, ${stats.air_m} m`, 'air'],
    stats.blobs ? ['Gotas', stats.blobs.toLocaleString('es-ES')] : null,
    ['Altura', `${stats.height} mm`],
    ['Filamento', `${stats.filament_m} m`],
    ['Tiempo de extrusión aproximado', hours ? `${hours} h ${minutes} min` : `${minutes} min`],
  ].filter(Boolean);
  $('#stats').replaceChildren(...rows.map(([term, value, cls]) => {
    const row = document.createElement('div');
    if (cls) row.className = cls;
    const dt = document.createElement('dt');
    dt.textContent = term;
    const dd = document.createElement('dd');
    dd.textContent = value;
    row.append(dt, dd);
    return row;
  }));
}

function renderHead(head) {
  const box = $('#head-check');
  const bad = head.hits > 0;
  box.hidden = false;
  box.classList.toggle('bad', bad);
  box.firstElementChild.className = bad ? 'ph ph-warning' : 'ph ph-check-circle';
  const part = head.part === 'block' ? 'el bloque calentador' : 'lo que rodea la punta de la boquilla';
  const mm = (value) => value?.toLocaleString('es-ES');
  const range = head.z_from === head.z_to ? `a Z ${mm(head.z_from)} mm` : `entre Z ${mm(head.z_from)} y ${mm(head.z_to)} mm`;
  box.lastElementChild.textContent = bad
    ? `El cabezal chocaría con lo ya impreso: ${part} se mete hasta ${mm(head.worst)} mm, ${range}. `
      + 'Baja el recorrido en Z, separa más las ondas o corrige las medidas del cabezal en Mi máquina.'
    : 'El cabezal pasa sin tocar lo ya impreso, con las medidas indicadas en Mi máquina.';
  $('#download-warning').hidden = !bad;
}

let previewTimer = 0;
let previewAbort = null;

function requestPreview({ fit = false, delay = 80 } = {}) {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    previewAbort?.abort();
    previewAbort = new AbortController();
    const design = state.design;
    $('#loading-bar').hidden = false;
    try {
      const { path, stats } = await fetchPreview(design.id, state.values.get(design.id), state.settings, previewAbort.signal);
      if (design !== state.design) return;
      const viewer = await ensureViewer();
      if (viewer) {
        showMessage('');
        setProgress(1);
        viewer.setPath(path, { fit, blobRadius: (state.values.get(design.id).blob ?? 2.4) / 2 });
      }
      renderStats(stats);
      renderHead(stats.head);
      $('#loading-bar').hidden = true;
    } catch (error) {
      if (error.name === 'AbortError') return;
      $('#loading-bar').hidden = true;
      showMessage('No se ha podido generar la vista previa. Comprueba que el servidor está en marcha y mueve un control para reintentar.');
    }
  }, delay);
}

let playing = false;

function setProgress(fraction) {
  $('#scrub').value = Math.round(fraction * 1000);
  state.viewer?.setProgress(fraction);
}

function setPlaying(on) {
  playing = on;
  const button = $('#play');
  button.firstElementChild.className = on ? 'ph ph-pause' : 'ph ph-play';
  button.setAttribute('aria-label', on ? 'Pausar el orden de impresión' : 'Reproducir el orden de impresión');
  if (!on) return;
  let fraction = Number($('#scrub').value) / 1000;
  if (fraction >= 1) fraction = 0;
  let last = performance.now();
  const tick = (now) => {
    if (!playing) return;
    fraction = Math.min(1, fraction + (now - last) / 9000);
    last = now;
    setProgress(fraction);
    if (fraction >= 1) setPlaying(false);
    else requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function openStudio(id) {
  const design = designById(id);
  const designs = state.catalog.designs;
  const index = designs.indexOf(design);
  state.design = design;
  if (!state.values.has(id)) state.values.set(id, defaultsFor(design));

  $('#home').hidden = true;
  $('#studio').hidden = false;
  document.title = `${design.name} - Thin Air`;
  $('#design-family').textContent = familyById(design.family).name;
  $('#design-name').textContent = design.name;
  $('#design-blurb').textContent = design.blurb;
  $('#design-note').textContent = design.note;
  $('#prev-design').href = `#/design/${designs[(index - 1 + designs.length) % designs.length].id}`;
  $('#next-design').href = `#/design/${designs[(index + 1) % designs.length].id}`;
  $('#download-error').hidden = true;
  $('.panel-scroll').scrollTop = 0;
  window.scrollTo(0, 0);

  setPlaying(false);
  renderSliders($('#params'), design.params, state.values.get(id), onParamChange);
  $('#sketch').hidden = !design.draws;
  if (design.draws) {
    drawSketch();
    drawWaveIcons();
  }
  state.viewer?.start();
  requestPreview({ fit: true, delay: 0 });
  ensureViewer().then((viewer) => viewer?.start());
}

function showHome() {
  $('#studio').hidden = true;
  $('#home').hidden = false;
  document.title = 'Thin Air - estudio de trayectorias para FullControl';
  setPlaying(false);
  state.viewer?.stop();
  requestAnimationFrame(() => state.thumbs.forEach((t) => t.draw()));
}

function shuffle() {
  const values = state.values.get(state.design.id);
  for (const spec of state.design.params) {
    if (spec.choices.length) {
      values[spec.key] = Math.floor(Math.random() * spec.choices.length);
      continue;
    }
    // stay within the middle of the range around the default so results remain printable
    const span = (spec.max - spec.min) * 0.35;
    const raw = spec.default + (Math.random() * 2 - 1) * span;
    const snapped = Math.round((raw - spec.min) / spec.step) * spec.step + spec.min;
    values[spec.key] = Number(Math.min(spec.max, Math.max(spec.min, snapped)).toFixed(decimals(spec.step)));
  }
  renderSliders($('#params'), state.design.params, values, onParamChange);
  if (state.design.draws) drawSketch();
  requestPreview({ fit: true, delay: 0 });
}

function reset() {
  state.values.set(state.design.id, defaultsFor(state.design));
  renderSliders($('#params'), state.design.params, state.values.get(state.design.id), onParamChange);
  if (state.design.draws) drawSketch();
  requestPreview({ fit: true, delay: 0 });
}

async function download() {
  const button = $('#download'), label = $('span', button), error = $('#download-error');
  button.disabled = true;
  label.textContent = 'Generando G-code';
  error.hidden = true;
  try {
    const response = await fetch('/api/gcode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        design: state.design.id,
        params: state.values.get(state.design.id),
        settings: state.settings,
        printer: state.printer,
      }),
    });
    if (!response.ok) throw new Error(String(response.status));
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = `thin-air-${state.design.id}.gcode`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (failure) {
    error.textContent = 'No se ha podido generar el G-code. Comprueba que el servidor está en marcha y vuelve a intentarlo.';
    error.hidden = false;
  } finally {
    button.disabled = false;
    label.textContent = 'Descargar G-code';
  }
}

// ------------------------------------------------------------------ start

function route() {
  const match = location.hash.match(/^#\/design\/([\w-]+)/);
  if (match && designById(match[1])) openStudio(match[1]);
  else showHome();
}

function wireUp() {
  for (const link of document.querySelectorAll('[data-scroll]')) {
    link.addEventListener('click', (event) => {
      event.preventDefault();
      if (!$('#studio').hidden) location.hash = '#/';
      requestAnimationFrame(() => document.getElementById(link.dataset.scroll).scrollIntoView());
    });
  }
  $('#scrub').addEventListener('input', (event) => {
    setPlaying(false);
    state.viewer?.setProgress(Number(event.target.value) / 1000);
  });
  $('#play').addEventListener('click', () => setPlaying(!playing));
  $('#shuffle').addEventListener('click', shuffle);
  $('#reset').addEventListener('click', reset);
  $('#download').addEventListener('click', download);
  wireSketch();
  darkScheme.addEventListener('change', () => {
    state.viewer?.setPalette(palette());
    drawWaveIcons();
    state.thumbs.forEach((t) => t.draw());
  });
  window.addEventListener('hashchange', route);
}

async function start() {
  try {
    const response = await fetch('/api/catalog');
    if (!response.ok) throw new Error(String(response.status));
    state.catalog = await response.json();
  } catch (error) {
    $('#catalogue-error').hidden = false;
    return;
  }
  state.settings = defaultsOf(state.catalog.settings);
  state.printer = state.catalog.default_printer;
  const known = loadMachine();
  buildHome();
  wireMachine();
  showMachineSummary();
  renderSettings($('#settings'), state.catalog.settings, state.settings, onSettingChange);
  wireUp();
  route();
  if (!known) openMachine({ first: true });
}

start();
