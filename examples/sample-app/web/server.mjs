// Serves the web app and forwards /api/* to the todo API, so the browser talks to one origin.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const PUBLIC = fileURLToPath(new URL("./public/", import.meta.url));
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css" };

export function makeServer(apiUrl = process.env.API_URL || "http://127.0.0.1:8000") {
  return createServer(async (req, res) => {
    if (req.url.startsWith("/api/")) return forward(req, res, apiUrl);
    const path = normalize(req.url.split("?")[0] === "/" ? "/index.html" : req.url.split("?")[0]);
    if (path.includes("..")) return send(res, 400, "bad path");
    try {
      const body = await readFile(join(PUBLIC, path));
      res.writeHead(200, { "Content-Type": TYPES[extname(path)] || "application/octet-stream" });
      res.end(body);
    } catch {
      send(res, 404, "not found");
    }
  });
}

// Only the method, path, content type and body go through: the API rejects cross-origin headers.
async function forward(req, res, apiUrl) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  try {
    const r = await fetch(apiUrl + req.url.slice(4), {
      method: req.method,
      headers: req.headers["content-type"] ? { "Content-Type": req.headers["content-type"] } : {},
      body: chunks.length ? Buffer.concat(chunks) : undefined,
    });
    res.writeHead(r.status, { "Content-Type": r.headers.get("content-type") || "application/json" });
    res.end(Buffer.from(await r.arrayBuffer()));
  } catch {
    send(res, 502, JSON.stringify({ error: "the todo service is not answering" }));
  }
}

function send(res, code, text) {
  res.writeHead(code, { "Content-Type": "text/plain; charset=utf-8" });
  res.end(text);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  makeServer().listen(5173, "127.0.0.1", () => console.log("web on http://127.0.0.1:5173"));
}
