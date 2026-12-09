import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { makeServer } from "../server.mjs";

function listen(server) {
  return new Promise((ok) => server.listen(0, "127.0.0.1", () => ok(`http://127.0.0.1:${server.address().port}`)));
}

test("serves the page", async () => {
  const web = makeServer("http://127.0.0.1:1");
  const url = await listen(web);
  const r = await fetch(url + "/");
  assert.equal(r.status, 200);
  assert.match(await r.text(), /<h1>Todos<\/h1>/);
  web.close();
});

test("forwards /api to the API without browser origin headers", async () => {
  let seen;
  const api = createServer((req, res) => {
    seen = { url: req.url, origin: req.headers.origin };
    res.writeHead(200, { "Content-Type": "application/json" }).end("[]");
  });
  const web = makeServer(await listen(api));
  const url = await listen(web);
  const r = await fetch(url + "/api/todos", { headers: { Origin: "http://evil.example" } });
  assert.equal(r.status, 200);
  assert.deepEqual(seen, { url: "/todos", origin: undefined });
  web.close(); api.close();
});

test("a missing API is a 502, not a crash", async () => {
  const web = makeServer("http://127.0.0.1:1");
  const url = await listen(web);
  assert.equal((await fetch(url + "/api/todos")).status, 502);
  web.close();
});

test("refuses paths outside public", async () => {
  const web = makeServer("http://127.0.0.1:1");
  const url = await listen(web);
  const r = await fetch(url + "/%2e%2e/server.mjs");
  assert.notEqual(r.status, 200);
  web.close();
});
