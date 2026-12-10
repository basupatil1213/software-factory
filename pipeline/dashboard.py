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

from pipeline import config, runner, stages, status

DOCS = {".md", ".log", ".txt", ".json"}


def items(cfg, me: str) -> list[dict]:
    status.mark_interrupted()
    with status.connect() as c:
        cur = c.execute("""
            SELECT i.id, i.type, i.title, i.stage, i.state, i.question, i.rounds, i.owner, i.step, i.step_since,
                   p.name AS owner_name, p.github AS owner_github,
                   i.created_at, coalesce(sum(r.cost_usd), 0)::float AS cost,
                   (SELECT from_agent FROM factory.handoffs h WHERE h.item_id = i.id ORDER BY h.id DESC LIMIT 1) AS last_agent,
                   (SELECT max(created_at) FROM factory.handoffs h WHERE h.item_id = i.id) AS last_at
            FROM factory.items i LEFT JOIN factory.runs r ON r.item_id = i.id
            LEFT JOIN factory.people p ON p.email = i.owner
            WHERE i.project = %s GROUP BY i.id, p.email ORDER BY i.created_at DESC LIMIT 200""", (cfg.project,))
        rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
    order = {"waiting": 0, "running": 1, "interrupted": 2}
    for r in rows:
        r["mine"] = r["owner"] in (None, me)
        if r["question"] and r["type"] == "security" and not r["mine"]:
            r["question"] = "Waiting on its owner."  # the question describes the hole
        state = cfg.root / "work" / r["id"] / "state.json"
        saved = json.loads(state.read_text()) if r["mine"] and state.exists() else {}
        r["finished"], r["request"] = saved.get("finished"), (saved.get("request") or "")[:600] or None
        r["step_model"] = cfg.model_for(r["step"].rsplit("-r", 1)[0]) if r["step"] else None
        r["latest"] = last_line(cfg.root / "work" / r["id"] / "live.jsonl") if r["mine"] and r["step"] else None
    with status.connect() as c:  # who worked on each item, in order, for the cards
        steps = c.execute("""SELECT item_id, from_agent, to_agent, verdict, summary, created_at FROM factory.handoffs
                             WHERE item_id = ANY(%s) ORDER BY id""", ([r["id"] for r in rows],)).fetchall()
    by = {}
    for item, agent, to, verdict, said, at in steps:
        by.setdefault(item, []).append({"agent": agent, "to": to, "verdict": verdict, "summary": said, "at": at})
    for r in rows:
        r["steps"] = by.get(r["id"], [])
    return sorted(rows, key=lambda r: order.get(r["state"], 3))


def last_line(path: Path) -> dict | None:
    """The newest line of an agent's live feed, read from the end of the file."""
    try:
        with path.open("rb") as f:
            f.seek(max(0, f.seek(0, 2) - 8192))
            return json.loads(f.read().splitlines()[-1])
    except (OSError, ValueError, IndexError):
        return None


def live(cfg, item: str, after: int) -> dict:
    """The item's live feed from a byte offset; from the start, only the newest 300 lines."""
    p = cfg.root / "work" / item / "live.jsonl"
    old = p.with_name("audit.jsonl")  # items from before the live feed: their tool calls
    if "/" in item or ".." in item or not (p.is_file() or old.is_file()):
        return {"lines": [], "next": 0}
    if not p.is_file():
        rows = [json.loads(x) for x in old.read_bytes().splitlines() if x.strip()]
        rows = [{"at": r["at"], "agent": r["agent"], "kind": "tool", "tool": r["tool"], "text": r["input"]} for r in rows]
        return {"lines": [] if after else rows[-300:], "next": 1}
    data = p.read_bytes()
    raw = data[after:] if 0 < after <= len(data) else data
    rows = [json.loads(x) for x in raw.splitlines() if x.strip()]
    return {"lines": rows if after else rows[-300:], "next": len(data)}


def agents(cfg) -> dict:
    """Each agent's work in the last 24 hours, for the agents panel."""
    with status.connect() as c:
        rows = c.execute("""
            SELECT r.agent, count(*), coalesce(sum(r.cost_usd), 0)::float,
                   coalesce(sum(extract(epoch FROM r.ended_at - r.started_at)), 0)::float
            FROM factory.runs r JOIN factory.items i ON i.id = r.item_id
            WHERE i.project = %s AND r.ended_at > now() - interval '24 hours'
            GROUP BY r.agent ORDER BY 3 DESC""", (cfg.project,)).fetchall()
        used = c.execute("""SELECT DISTINCT ON (r.agent) r.agent, r.model FROM factory.runs r
                            JOIN factory.items i ON i.id = r.item_id
                            WHERE i.project = %s AND r.model IS NOT NULL ORDER BY r.agent, r.started_at DESC""",
                         (cfg.project,)).fetchall()
    # each agent's model: the one it last ran on here, else the one the config gives it
    models = {p.stem: cfg.model_for(p.stem) for p in runner.AGENTS_DIR.glob("*.md")} | dict(used)
    return {"agents": [dict(agent=a, runs=n, cost=c, seconds=t) for a, n, c, t in rows],
            "spend": sum(r[2] for r in rows), "models": models}


def timeline(cfg, item: str) -> dict:
    with status.connect() as c:
        steps = c.execute("""SELECT from_agent, to_agent, verdict, file, summary, created_at FROM factory.handoffs
                             WHERE item_id = %s ORDER BY id""", (item,)).fetchall()
        runs = c.execute("""SELECT agent, model, status, cost_usd::float, started_at, ended_at FROM factory.runs
                            WHERE item_id = %s ORDER BY started_at""", (item,)).fetchall()
    work = cfg.root / "work" / item
    return {"steps": [dict(agent=a, to=t, verdict=v, file=Path(f).name if f else None, summary=s, at=at)
                      for a, t, v, f, s, at in steps],
            "runs": [dict(agent=a, model=m, status=s, cost=c, seconds=(e - b).total_seconds()) for a, m, s, c, b, e in runs],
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
                return self._send(200, page.replace("__TOKEN__", token).replace("__PROJECT__", html.escape(cfg.project))
                                         .replace("__COST__", "true" if config.pays_per_token() else "false"),
                                  "text/html")
            if parts == ["api", "agents"]:
                return self._json(agents(cfg))
            if parts == ["api", "items"]:
                return self._json({"items": items(cfg, me), "now": datetime.now().astimezone()})
            if len(parts) == 3 and parts[:2] == ["api", "live"]:
                after = (parse_qs(u.query).get("after") or ["0"])[0]
                return self._json(live(cfg, parts[2], int(after) if after.isdigit() else 0))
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
    status.init()  # the tables this page reads, after an upgrade
    try:  # so teammates see a name and a GitHub login, not only a git email
        login = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True,
                               timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        login = None
    status.remember(stages.owner(), stages.git_name(), login)
    server = ThreadingHTTPServer(("127.0.0.1", port), None)
    server.RequestHandlerClass = handler(cfg, str(Path(config_path).resolve()), token, server.server_port)
    print(f"Dashboard: http://127.0.0.1:{server.server_port}  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

