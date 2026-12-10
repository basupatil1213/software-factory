"""`factory dashboard`: a page on this machine that shows every item live and takes your answers.
It reads the status database and the work folder; nothing new to run or host."""
import hmac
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
                   i.created_at, coalesce(sum(r.cost_usd), 0)::float AS cost
            FROM factory.items i LEFT JOIN factory.runs r ON r.item_id = i.id
            WHERE i.project = %s GROUP BY i.id ORDER BY i.created_at DESC LIMIT 200""", (cfg.project,))
        rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
    order = {"waiting": 0, "running": 1, "interrupted": 2}
    for r in rows:
        r["mine"] = r["owner"] in (None, me)
        if r["question"] and r["type"] == "security" and not r["mine"]:
            r["question"] = "Waiting on its owner."  # the question describes the hole
        state = cfg.root / "work" / r["id"] / "state.json"
        r["finished"] = json.loads(state.read_text()).get("finished") if r["mine"] and state.exists() else None
    return sorted(rows, key=lambda r: order.get(r["state"], 3))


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
                return self._send(200, PAGE.replace("__TOKEN__", token).replace("__PROJECT__", cfg.project),
                                  "text/html")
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


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Factory: __PROJECT__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--ink:#1d2433;--soft:#5b6578;--line:#e3e6ec;--bg:#f7f8fa;--card:#fff;--wait:#b45309;--waitbg:#fff7ed;
--run:#1d4ed8;--runbg:#eff4ff;--ok:#047857;--okbg:#ecfdf5;--bad:#b91c1c;--badbg:#fef2f2}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 ui-sans-serif,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg)}
header{padding:14px 24px;border-bottom:1px solid var(--line);background:var(--card);display:flex;gap:16px;align-items:baseline}
header h1{font-size:16px;margin:0}header span{color:var(--soft)}
main{display:grid;grid-template-columns:minmax(320px,420px) 1fr;min-height:calc(100vh - 52px)}
#list{border-right:1px solid var(--line);overflow:auto;max-height:calc(100vh - 52px)}
.item{padding:12px 16px;border-bottom:1px solid var(--line);cursor:pointer;background:var(--card)}
.item:hover,.item.on{background:#f1f4f9}.item .t{font-weight:600}.item .m{color:var(--soft);font-size:12px}
.chip{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;margin-right:6px}
.waiting{color:var(--wait);background:var(--waitbg)}.running,.interrupted{color:var(--run);background:var(--runbg)}
.done{color:var(--ok);background:var(--okbg)}.failed,.stopped{color:var(--bad);background:var(--badbg)}
.live{color:var(--run);font-size:12px}.live:before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;
background:var(--run);margin-right:6px;animation:p 1.2s infinite}@keyframes p{50%{opacity:.25}}
#detail{padding:20px 28px;overflow:auto;max-height:calc(100vh - 52px)}#detail h2{margin:0 0 4px;font-size:18px}
.q{border:1px solid #f3d3a8;background:var(--waitbg);padding:12px 14px;border-radius:8px;margin:14px 0;white-space:pre-wrap}
textarea{width:100%;min-height:70px;font:inherit;padding:8px;border:1px solid var(--line);border-radius:6px;margin-top:8px}
button{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid var(--ink);background:var(--ink);color:#fff;cursor:pointer;margin-top:6px}
button.ghost{background:#fff;color:var(--ink)}
table{border-collapse:collapse;width:100%;margin:10px 0 18px}td,th{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);font-size:13px}
th{color:var(--soft);font-weight:500}a{color:var(--run);cursor:pointer;text-decoration:none}a:hover{text-decoration:underline}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;font-size:12.5px}
.empty{color:var(--soft);padding:40px}.fin{background:var(--okbg);padding:10px 14px;border-radius:8px;margin:12px 0;overflow-wrap:anywhere}
</style></head><body>
<header><h1>Factory</h1><span>__PROJECT__</span><span id="sum"></span></header>
<main><div id="list"></div><div id="detail"><div class="empty">Pick an item.</div></div></main>
<script>
const TOKEN="__TOKEN__";let sel=null,data=[],now=new Date(),docOpen=null;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ago=t=>{const s=Math.max(0,(now-new Date(t))/1000);return s<60?Math.round(s)+"s":s<3600?Math.round(s/60)+"m":(s/3600).toFixed(1)+"h"};
const link=s=>esc(s).replace(/https:\/\/[^\s,]+/g,u=>`<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
async function load(){const r=await (await fetch("/api/items")).json();data=r.items;now=new Date(r.now);
 const w=data.filter(i=>i.state=="waiting").length,run=data.filter(i=>i.state=="running").length;
 document.getElementById("sum").textContent=`${w} waiting on you, ${run} running`;
 document.getElementById("list").innerHTML=data.map(i=>`<div class="item ${i.id==sel?"on":""}" onclick="pick('${i.id}')">
  <div><span class="chip ${i.state}">${esc(i.state)}</span><span class="t">${esc(i.title)}</span></div>
  <div class="m">${esc(i.type)} · ${esc(i.stage)} · round ${i.rounds} · $${i.cost.toFixed(2)} · ${ago(i.created_at)} ago${i.mine?"":" · "+esc(i.owner)}</div>
  ${i.step?`<div class="live">${esc(i.step)} working for ${ago(i.step_since)}</div>`:""}</div>`).join("")||'<div class="empty">No items yet.</div>';
 if(sel)detail(false)}
function pick(id){sel=id;docOpen=null;load()}
async function detail(full=true){const i=data.find(x=>x.id==sel);if(!i)return;const t=await (await fetch("/api/item/"+sel)).json();
 const el=document.getElementById("detail");const typing=el.querySelector("textarea");const draft=typing?typing.value:"";
 if(typing&&document.activeElement==typing)return;
 const cost={};t.runs.forEach(r=>cost[r.agent]=(cost[r.agent]||0)+(r.cost||0));
 el.innerHTML=`<h2>${esc(i.title)}</h2><div class="m"><span class="chip ${i.state}">${esc(i.state)}</span>${esc(i.type)} · ${esc(i.stage)} · $${i.cost.toFixed(2)} · item ${esc(i.id)}</div>
 ${i.step?`<p class="live">${esc(i.step)} working for ${ago(i.step_since)}</p>`:""}
 ${i.finished?`<div class="fin">${link(i.finished)}</div>`:""}
 ${i.question?`<div class="q">${link(i.question)}</div>${i.state=="waiting"&&i.mine?`<textarea placeholder="Your answer. &quot;stop&quot; ends the item.">${esc(draft)}</textarea>
 <button onclick="send()">Send answer</button> <button class="ghost" onclick="send('stop')">Stop item</button> <span id="err"></span>`:""}`:""}
 <h3>Steps</h3><table><tr><th>When</th><th>Agent</th><th>Verdict</th><th>Document</th></tr>
 ${t.steps.map(s=>`<tr><td>${new Date(s.at).toLocaleTimeString()}</td><td>${esc(s.agent)} → ${esc(s.to)}</td><td>${esc(s.verdict||"")}</td>
 <td>${s.file?`<a onclick="openDoc('${esc(s.file)}')">${esc(s.file)}</a>`:""}</td></tr>`).join("")}</table>
 <h3>Agent runs</h3><table><tr><th>Agent</th><th>Status</th><th>Time</th><th>Cost</th></tr>
 ${t.runs.map(r=>`<tr><td>${esc(r.agent)}</td><td>${esc(r.status)}</td><td>${Math.round(r.seconds/60)}m ${Math.round(r.seconds%60)}s</td><td>$${(r.cost||0).toFixed(2)}</td></tr>`).join("")}</table>
 <h3>All documents</h3><p>${t.docs.map(d=>`<a onclick="openDoc('${esc(d)}')">${esc(d)}</a>`).join(" · ")||"None yet."}</p><div id="doc"></div>`;
 if(docOpen)openDoc(docOpen)}
async function openDoc(n){docOpen=n;const r=await fetch(`/doc/${sel}/${encodeURIComponent(n)}`);
 document.getElementById("doc").innerHTML=`<h3>${esc(n)}</h3><pre>${esc(r.ok?await r.text():"Not available.")}</pre>`}
async function send(text){const ta=document.querySelector("#detail textarea");text=text||ta.value;
 const r=await fetch("/answer",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},
  body:new URLSearchParams({token:TOKEN,item:sel,text})});
 if(r.ok){ta.value="";ta.blur();load()}else document.getElementById("err").textContent=(await r.json()).error}
load();setInterval(load,3000);
</script></body></html>
"""
