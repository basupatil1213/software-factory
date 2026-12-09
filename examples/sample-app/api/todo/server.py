"""HTTP routes for the todo API."""
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from todo import store

DB = store.connect("todos.db")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/todos":
            return self._send(200, store.all_todos(DB))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/todos":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            try:
                return self._send(201, store.add(DB, body.get("title", "")))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if m := re.fullmatch(r"/todos/(\d+)/done", self.path):
            todo = store.mark_done(DB, int(m[1]))
            return self._send(200 if todo else 404, todo or {"error": "not found"})
        self._send(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
