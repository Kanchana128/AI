import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const root = resolve(import.meta.dirname, "../..");
const loader = pathToFileURL(resolve(root, "node_modules/pyodide/pyodide.mjs"));
const { loadPyodide } = await import(loader);
const python = await loadPyodide();

python.FS.mkdir("/knowq");
python.FS.mount(python.FS.filesystems.NODEFS, { root }, "/knowq");
python.runPython(`
import sys
sys.dont_write_bytecode = True
sys.path[:0] = ["/knowq/netlify/server/vendor", "/knowq"]
from netlify.server.wsgi import handle, MAX_CONTENT_LENGTH
`);
const handle = python.globals.get("handle");
const maxContentLength = python.globals.get("MAX_CONTENT_LENGTH");

async function readBody(stream) {
  const chunks = [];
  let size = 0;
  const reader = stream.getReader();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maxContentLength) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const bytes = Buffer.concat(chunks, size);
  return new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
}

export default async function serve(request) {
  const body = request.body ? await readBody(request.body) : new Uint8Array();
  if (body === null) {
    return new Response("Request body is too large.", { status: 413 });
  }

  const result = handle(request.url, request.method, JSON.stringify([...request.headers]), body);
  try {
    const [status, headers, data] = result.toJs({ create_pyproxies: false });
    const hasBody = request.method !== "HEAD" && ![204, 205, 304].includes(status);
    return new Response(hasBody ? data : null, { status, headers });
  } finally {
    result.destroy();
  }
}
