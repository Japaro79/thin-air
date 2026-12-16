// Where toolpaths come from. Two modes, same answers:
//  - server: the local Starlette app (python -m uvicorn fcdesigner.server:app) answers /api/*.
//  - static: the published site has no server. The catalogue and every design's default preview
//    were generated at build time (scripts/build_site.py); anything else runs the same Python
//    code in the browser with Pyodide, inside a worker so the page never freezes.

const PYODIDE_LOADING = 'Cargando el motor de Python en tu navegador. La primera vez tarda unos segundos.';

let mode = null;          // 'server' | 'static'
let catalog = null;
let worker = null;
let workerReady = false;
let nextId = 1;
const jobs = new Map();   // id -> { resolve, reject }

export class EngineError extends Error {}

function abortError() {
  return new DOMException('The request was aborted.', 'AbortError');
}

// scripts/build_site.py marks the published page with <meta name="thin-air-mode" content="static">.
const staticSite = () => document.querySelector('meta[name="thin-air-mode"]')?.content === 'static';

export async function loadCatalog() {
  if (!staticSite()) {
    const response = await fetch('api/catalog');
    if (!response.ok) throw new EngineError(`Catalogue failed (${response.status})`);
    mode = 'server';
    catalog = await response.json();
    return catalog;
  }
  const response = await fetch('static/data/catalog.json');
  if (!response.ok) throw new EngineError(`Catalogue failed (${response.status})`);
  mode = 'static';
  catalog = await response.json();
  return catalog;
}

// ------------------------------------------------------------ static mode

const sameValue = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function isDefault(design, params = {}, settings = {}) {
  const spec = catalog.designs.find((d) => d.id === design);
  if (!spec) return false;
  const paramsOk = Object.entries(params).every(([key, value]) => {
    if (key === 'drawing') return sameValue(value, spec.default_drawing);
    const p = spec.params.find((q) => q.key === key);
    return p && Number(value) === Number(p.default);
  });
  const settingsOk = Object.entries(settings).every(([key, value]) => {
    const p = catalog.settings.find((q) => q.key === key);
    return p && Number(value) === Number(p.default);
  });
  return paramsOk && settingsOk;
}

let defaultStats = null;
async function staticPreview(design) {
  defaultStats ??= fetch('static/data/previews/stats.json').then((r) => r.json());
  const [buffer, stats] = await Promise.all([
    fetch(`static/data/previews/${design}.bin`).then((r) => {
      if (!r.ok) throw new EngineError(`Preview failed (${r.status})`);
      return r.arrayBuffer();
    }),
    defaultStats,
  ]);
  return { buffer, stats: stats[design] };
}

function startWorker() {
  if (worker) return;
  worker = new Worker(new URL('./engine-worker.js', import.meta.url), { type: 'module' });
  worker.onmessage = ({ data }) => {
    if (data.ready) { workerReady = true; return; }
    const job = jobs.get(data.id);
    if (!job) return;
    jobs.delete(data.id);
    if (data.error) job.reject(new EngineError(data.error));
    else job.resolve(data);
  };
  worker.onerror = (event) => {
    for (const job of jobs.values()) job.reject(new EngineError(event.message || 'Engine failed'));
    jobs.clear();
  };
}

// Only the newest preview matters while a slider is dragged: one job runs, one waits, and a
// waiting job is replaced (its caller sees an AbortError) when a newer one arrives.
let running = false;
let waiting = null;

function runInWorker(op, body, signal) {
  startWorker();
  return new Promise((resolve, reject) => {
    const entry = { op, body, resolve, reject, signal };
    if (signal?.aborted) return reject(abortError());
    signal?.addEventListener('abort', () => {
      if (waiting === entry) waiting = null;
      reject(abortError());
    }, { once: true });
    if (op === 'preview' && running) {
      waiting?.reject(abortError());
      waiting = entry;
      return;
    }
    dispatch(entry);
  });
}

function dispatch(entry) {
  const id = nextId++;
  if (entry.op === 'preview') running = true;
  const settle = () => {
    if (entry.op !== 'preview') return;
    running = false;
    const next = waiting;
    waiting = null;
    if (next) dispatch(next);
  };
  jobs.set(id, {
    resolve: (data) => { settle(); entry.resolve(data); },
    reject: (error) => { settle(); entry.reject(error); },
  });
  worker.postMessage({ id, op: entry.op, body: entry.body });
}

// -------------------------------------------------------------- public API

/** True when the next request has to wait for Python to load in the browser. */
export function needsWarmup(design, params, settings) {
  return mode === 'static' && !workerReady && !isDefault(design, params, settings);
}

/** Start loading Python ahead of time (static mode only). */
export function warmUp() {
  if (mode === 'static') startWorker();
}

export const loadingMessage = PYODIDE_LOADING;

export async function preview(design, params = {}, settings = {}, signal) {
  if (mode === 'server') {
    const response = await fetch('api/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ design, params, settings }),
      signal,
    });
    if (!response.ok) throw new EngineError(`Preview failed (${response.status})`);
    return { buffer: await response.arrayBuffer(), stats: JSON.parse(response.headers.get('X-Stats')) };
  }
  if (isDefault(design, params, settings)) return staticPreview(design);
  const { buffer, stats } = await runInWorker('preview', { design, params, settings }, signal);
  return { buffer, stats };
}

export async function gcode(body) {
  if (mode === 'server') {
    const response = await fetch('api/gcode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new EngineError(String(response.status));
    return response.blob();
  }
  const { text } = await runInWorker('gcode', body);
  return new Blob([text], { type: 'text/plain' });
}
