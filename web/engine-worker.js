// Runs Thin Air's Python code (fcdesigner) in the browser with Pyodide.
// The package is unpacked from static/py/fcdesigner.zip, built by scripts/build_site.py.
import { loadPyodide } from 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs';

const FULLCONTROL = 'fullcontrol==0.1.2';

async function boot() {
  const pyodide = await loadPyodide();
  await pyodide.loadPackage(['micropip', 'numpy', 'pydantic']);
  const micropip = pyodide.pyimport('micropip');
  await micropip.install(FULLCONTROL);
  const archive = await fetch(new URL('./py/fcdesigner.zip', import.meta.url));
  if (!archive.ok) throw new Error(`fcdesigner.zip failed (${archive.status})`);
  pyodide.unpackArchive(await archive.arrayBuffer(), 'zip');
  pyodide.runPython(`
import json
from fcdesigner import api

def run(op, body_json):
    body = json.loads(body_json)
    try:
        if op == "preview":
            data, info = api.preview(body)
            return {"buffer": data, "stats": json.dumps(info)}
        text, filename = api.gcode(body)
        return {"text": text, "filename": filename}
    except api.ApiError as error:
        return {"error": str(error)}
`);
  self.postMessage({ ready: true });
  return pyodide.globals.get('run');
}

const ready = boot();

self.onmessage = async ({ data: { id, op, body } }) => {
  try {
    const run = await ready;
    const result = run(op, JSON.stringify(body)).toJs({ dict_converter: Object.fromEntries });
    if (result.error) {
      self.postMessage({ id, error: result.error });
    } else if (op === 'preview') {
      const bytes = result.buffer;  // Uint8Array copied out of the Python heap
      const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
      self.postMessage({ id, buffer, stats: JSON.parse(result.stats) }, [buffer]);
    } else {
      self.postMessage({ id, text: result.text, filename: result.filename });
    }
  } catch (error) {
    self.postMessage({ id, error: String(error?.message || error) });
  }
};
