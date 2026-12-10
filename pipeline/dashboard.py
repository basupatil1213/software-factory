"""`factory dashboard`: a page on this machine that shows every item live and takes your answers.
It reads the status database and the work folder; nothing new to run or host."""
import hmac
import html
import json
import secrets
import subprocess
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pipeline import stages, status

DOCS = {".md", ".log", ".txt", ".json"}


def items(cfg, me: str) -> list[dict]:
    status.mark_interrupted()
    with status.connect() as c:
        cur = c.execute("""
            SELECT i.id, i.type, i.title, i.stage, i.state, i.question, i.rounds, i.owner, i.step, i.step_since,
                   i.created_at, coalesce(sum(r.cost_usd), 0)::float AS cost,
                   (SELECT from_agent FROM factory.handoffs h WHERE h.item_id = i.id ORDER BY h.id DESC LIMIT 1) AS last_agent,
                   (SELECT max(created_at) FROM factory.handoffs h WHERE h.item_id = i.id) AS last_at
            FROM factory.items i LEFT JOIN factory.runs r ON r.item_id = i.id
            WHERE i.project = %s GROUP BY i.id ORDER BY i.created_at DESC LIMIT 200""", (cfg.project,))
        rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
    order = {"waiting": 0, "running": 1, "interrupted": 2}
    for r in rows:
        r["mine"] = r["owner"] in (None, me)
        if r["question"] and r["type"] == "security" and not r["mine"]:
            r["question"] = "Waiting on its owner."  # the question describes the hole
        state = cfg.root / "work" / r["id"] / "state.json"
        saved = json.loads(state.read_text()) if r["mine"] and state.exists() else {}
        r["finished"], r["request"] = saved.get("finished"), (saved.get("request") or "")[:600] or None
    with status.connect() as c:  # who worked on each item, in order, for the cards
        steps = c.execute("""SELECT item_id, from_agent, verdict, created_at FROM factory.handoffs
                             WHERE item_id = ANY(%s) ORDER BY id""", ([r["id"] for r in rows],)).fetchall()
    by = {}
    for item, agent, verdict, at in steps:
        by.setdefault(item, []).append({"agent": agent, "verdict": verdict, "at": at})
    for r in rows:
        r["steps"] = by.get(r["id"], [])
    return sorted(rows, key=lambda r: order.get(r["state"], 3))


def agents(cfg) -> dict:
    """Each agent's work in the last 24 hours, for the agents panel."""
    with status.connect() as c:
        rows = c.execute("""
            SELECT r.agent, count(*), coalesce(sum(r.cost_usd), 0)::float,
                   coalesce(sum(extract(epoch FROM r.ended_at - r.started_at)), 0)::float
            FROM factory.runs r JOIN factory.items i ON i.id = r.item_id
            WHERE i.project = %s AND r.ended_at > now() - interval '24 hours'
            GROUP BY r.agent ORDER BY 3 DESC""", (cfg.project,)).fetchall()
    return {"agents": [dict(agent=a, runs=n, cost=c, seconds=t) for a, n, c, t in rows],
            "spend": sum(r[2] for r in rows)}


def timeline(cfg, item: str) -> dict:
    with status.connect() as c:
        steps = c.execute("""SELECT from_agent, to_agent, verdict, file, created_at FROM factory.handoffs
                             WHERE item_id = %s ORDER BY id""", (item,)).fetchall()
        runs = c.execute("""SELECT agent, status, cost_usd::float, started_at, ended_at FROM factory.runs
                            WHERE item_id = %s ORDER BY started_at""", (item,)).fetchall()
    work = cfg.root / "work" / item
    return {"steps": [dict(agent=a, to=t, verdict=v, file=Path(f).name if f else None, at=at) for a, t, v, f, at in steps],
            "runs": [dict(agent=a, status=s, cost=c, seconds=(e - b).total_seconds()) for a, s, c, b, e in runs],
            "docs": sorted(p.name for p in work.iterdir() if p.suffix in DOCS) if work.is_dir() else []}


def doc(cfg, item: str, name: str) -> str | None:
    """A file in the item's own work folder, and nothing else."""
    work = (cfg.root / "work").resolve()
    p = (work / item / name).resolve()
    if p.parent.parent != work or p.suffix not in DOCS or not p.is_file():
        return None
    return p.read_text(errors="replace")


def answer(cfg, config_path: str, item: str, text: str) -> str | None:
    """Carry the item on with your answer, in its own process, the same as `factory answer`."""
    row = status.item(item)
    if row["state"] != "waiting" or row["owner"] not in (None, stages.owner()):
        return "This item is not waiting on you."
    log = cfg.root / "work" / item / "answer.log"
    subprocess.Popen([sys.executable, "-m", "pipeline.cli", "answer", config_path, item, text],
                     stdout=log.open("a"), stderr=subprocess.STDOUT, start_new_session=True,
                     cwd=Path(__file__).resolve().parent.parent)
    status.update_item(item, state="running", stage="Answered", question=None)
    return None


def handler(cfg, config_path: str, token: str, port: int):
    me, hosts = stages.owner(), {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: str, kind: str = "application/json"):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj):
            self._send(200, json.dumps(obj, default=lambda o: o.isoformat() if isinstance(o, datetime) else str(o)))

        def do_GET(self):
            if self.headers.get("Host") not in hosts:  # another site's name pointed at this port
                return self._send(403, "{}")
            u = urlparse(self.path)
            parts = [p for p in u.path.split("/") if p]
            if not parts:
                page = (Path(__file__).parent / "dashboard.html").read_text()
                return self._send(200, page.replace("__TOKEN__", token).replace("__PROJECT__", html.escape(cfg.project)),
                                  "text/html")
            if parts == ["api", "agents"]:
                return self._json(agents(cfg))
            if parts == ["api", "items"]:
                return self._json({"items": items(cfg, me), "now": datetime.now().astimezone()})
            if len(parts) == 3 and parts[:2] == ["api", "item"]:
                return self._json(timeline(cfg, parts[2]))
            if len(parts) == 3 and parts[0] == "doc" and (text := doc(cfg, parts[1], parts[2])) is not None:
                return self._send(200, text, "text/plain")
            self._send(404, "{}")

        def do_POST(self):
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
            got = lambda k: (form.get(k) or [""])[0]
            if self.headers.get("Host") not in hosts or not hmac.compare_digest(got("token"), token):
                return self._send(403, json.dumps({"error": "Reload the dashboard."}))
            if urlparse(self.path).path != "/answer" or not got("text").strip():
                return self._send(400, json.dumps({"error": "Write an answer."}))
            if err := answer(cfg, config_path, got("item"), got("text").strip()):
                return self._send(409, json.dumps({"error": err}))
            self._send(202, "{}")

    return H


def serve(cfg, config_path: str, port: int) -> None:
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", port), None)
    server.RequestHandlerClass = handler(cfg, str(Path(config_path).resolve()), token, server.server_port)
    print(f"Dashboard: http://127.0.0.1:{server.server_port}  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

