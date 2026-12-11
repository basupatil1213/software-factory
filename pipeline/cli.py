import argparse
import asyncio
import sys
from datetime import datetime

from pipeline import board as gh_board
from pipeline import config, knowledge, runner, stages, status


def make_board(cfg):
    fd = cfg.front_door
    return gh_board.GitHubBoard(fd["repo"], fd["project"], fd.get("account")) if fd.get("board") == "github" else None


def sync(cfg) -> int:
    board = make_board(cfg)
    if not board:
        print("err  no front_door board in the config")
        return 1
    with status.sync_lock() as mine:
        if not mine:
            print("ok   another sync is running")
            return 0
        board.setup()
        pipe = stages.Pipeline(cfg, board=board)
        status.mark_interrupted()
        for item in status.interrupted():
            print(f"run  {item}: resuming after an interruption")
            try:
                asyncio.run(pipe.resume(item))
            except Exception as e:
                print(f"err  {item}: {type(e).__name__}: {e}")
        for item, issue, used in status.waiting_on_board():
            fresh = [(cid, text) for cid, text in board.answers(issue) if cid > (used or 0) and text]
            if fresh:
                cid, text = fresh[-1]
                status.update_item(item, answered_comment=cid)
                print(f"run  {item}: your /answer on issue #{issue}")
                try:
                    asyncio.run(pipe.resume(item, text))
                except Exception as e:
                    print(f"err  {item}: {type(e).__name__}: {e}")
        for issue in board.new_issues(status.known_issues()):
            print(f"run  issue #{issue['number']}: {issue['title']}")
            try:
                asyncio.run(pipe.submit(f"{issue['title']}\n\n{issue['body']}".strip(), issue=issue["number"]))
            except Exception as e:  # one bad issue must not stop the rest
                print(f"err  issue #{issue['number']}: {type(e).__name__}: {e}")
        print(f"ok   {gh_board.sync_ratings(board, status)} new ratings")
    return 0


def check(path: str) -> int:
    try:
        cfg = config.load(path)
    except config.ConfigError as e:
        for line in str(e).splitlines():
            print(f"err  {line}")
        return 1
    stacks = sorted({r["stack"] for r in cfg.repos})
    models = {cfg.models["default"], *cfg.models["agents"].values(), *cfg.models["builders"].values()}
    print(f"ok   config valid, {len(cfg.repos)} repos, stacks: {', '.join(stacks)}")
    print(f"ok   models known: {len(models)}")
    for w in cfg.warnings:
        print(f"warn {w}")
    for kind, row in config.paths(cfg).items():
        print(f"{kind + ':':<10} {' > '.join(row)}")
    for n in config.notes(cfg):
        print(f"note {n}")
    return 0


def skills(cfg) -> int:
    """Each agent's skills after the project's changes, and where each skill comes from."""
    files = sorted(runner.AGENTS_DIR.glob("*.md")) + sorted((runner.FACTORY_DIR / "stacks").glob("*/*.md"))
    for f in files:
        name = f.stem if f.parent == runner.AGENTS_DIR else f"{f.stem} ({f.parent.name})"
        spec, _, _ = runner.load_agent(f.stem, f.parent)
        try:
            got = runner.agent_skills(cfg, f.stem, spec)
        except ValueError as e:
            got = [f"ERROR {e}"]
        print(f"{name:<28} {', '.join(got) or '-'}")
    print(f"\nproject skills: {cfg.skills_dir}/skills/<name>/SKILL.md (same name replaces the factory's)")
    return 0


def init(cfg) -> int:
    plugin = cfg.skills_dir / ".claude-plugin" / "plugin.json"
    if not plugin.exists():
        plugin.parent.mkdir(parents=True)
        (cfg.skills_dir / "skills").mkdir(exist_ok=True)
        plugin.write_text('{\n  "name": "project",\n  "description": "This project\'s own factory skills"\n}\n')
        print(f"ok   project skills folder: {cfg.skills_dir}")
    status.init()
    print("ok   status tables ready")
    if store := knowledge.open_store(cfg):
        where = cfg.knowledge_path if cfg.knowledge_store == "files" else cfg.knowledge_url
        print(f"ok   App Knowledge ({cfg.knowledge_store}) {store.init()}: {where}")
    else:
        print(f"ok   App Knowledge (gbrain) {status.init_knowledge(cfg.knowledge_url, cfg.knowledge_home)}: "
              f"{cfg.knowledge_url}")
    return 0


def ask_knowledge(cfg, job: str, text: str = "", team: bool = False) -> int:
    item = f"knowledge-{datetime.now():%Y%m%d-%H%M%S}"
    repos = "\n".join(f"- {r['name']} ({r['stack']}) at {cfg.root / r['path']}" for r in cfg.repos)
    prompt = f"Job: {job}\nRepos:\n{repos}\n" + (f"\nQuestion: {text}" if text else "")
    if team:  # what everyone's factory is doing now, from the shared status database
        prompt += f"\n\nThe team's work in flight (owner, stage, latest steps):\n{status.team_text(cfg.project)}"
    res = asyncio.run(runner.run_agent(cfg, item, "app-knowledge", prompt, worktree=cfg.root))
    print(res["text"])
    print(f"\n[{res['status']}, {res['turns']} turns, ${res['cost_usd'] or 0:.4f}]")
    return 0 if res["status"] == "ok" else 1


def show(cfg) -> int:
    status.mark_interrupted()
    for id_, kind, stage, state, rounds, cost, title, question in status.items():
        print(f"{id_}  {kind:<9} {stage:<12} {state:<8} r{rounds}  ${cost:.2f}  {title}")
        if question:
            print(f"    ? {question}")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="factory")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, help_ in [("check", "validate a project config and print each work type's path"),
                        ("init", "create the status tables and the App Knowledge store"),
                        ("bootstrap", "App Knowledge reads every repo and writes cited pages"),
                        ("status", "list work items, their stage, rounds and cost"),
                        ("sync", "run new board issues and copy handoff ratings into feedback"),
                        ("skills", "list each agent's skills and where each comes from")]:
        sub.add_parser(name, help=help_).add_argument("config")
    for name, help_ in [("ask", "ask App Knowledge a question"), ("submit", "send a request through the factory")]:
        s = sub.add_parser(name, help=help_)
        s.add_argument("config")
        s.add_argument("text")
        if name == "ask":
            s.add_argument("--team", action="store_true", help="also answer from what the team is working on")
        if name == "submit":
            s.add_argument("--security", action="store_true",
                           help="a security issue: its details stay off the board, and it takes the security path")
            s.add_argument("--plan-only", action="store_true",
                           help="stop once the plan is ready; answer \"build\" to build it")
    s = sub.add_parser("team", help="what everyone on the team is working on")
    s.add_argument("config")
    s.add_argument("--all", action="store_true", help="include finished and failed items")
    s = sub.add_parser("doctor", help="check this machine and a project config, and say how to fix each gap")
    s.add_argument("config", nargs="?")
    s = sub.add_parser("resume", help="carry on an interrupted item (the laptop slept or the process ended)")
    s.add_argument("config")
    s.add_argument("item")
    s = sub.add_parser("stop", help="end a waiting or interrupted item; nothing merges or pushes")
    s.add_argument("config")
    s.add_argument("item")
    s = sub.add_parser("dashboard", help="a live page on this machine: every item, its steps and documents; answer from it")
    s.add_argument("config")
    s.add_argument("--port", type=int, default=8765)
    s = sub.add_parser("answer", help="answer a waiting item; it carries on from where it stopped (\"stop\" ends it)")
    s.add_argument("config")
    s.add_argument("item")
    s.add_argument("text")
    a = p.parse_args()
    if a.cmd == "doctor":
        from pipeline import doctor
        sys.exit(doctor.doctor(a.config))
    if a.cmd == "check":
        sys.exit(check(a.config))
    cfg = config.load(a.config)
    status.use(cfg.status_url)
    if a.cmd == "team":
        status.mark_interrupted()
        print(status.team_text(cfg.project, open_only=not a.all))
        sys.exit(0)
    if a.cmd == "init":
        sys.exit(init(cfg))
    if a.cmd == "bootstrap":
        sys.exit(ask_knowledge(cfg, "Bootstrap"))
    if a.cmd == "ask":
        sys.exit(ask_knowledge(cfg, "Answer", a.text, team=a.team))
    if a.cmd == "status":
        sys.exit(show(cfg))
    if a.cmd == "skills":
        sys.exit(skills(cfg))
    if a.cmd == "resume":
        status.mark_interrupted()
        asyncio.run(stages.Pipeline(cfg, board=make_board(cfg)).resume(a.item))
        sys.exit(show(cfg))
    if a.cmd == "stop":
        stages.Pipeline(cfg, board=make_board(cfg)).stop(a.item)
        sys.exit(show(cfg))
    if a.cmd == "answer":
        asyncio.run(stages.Pipeline(cfg, board=make_board(cfg)).resume(a.item, a.text))
        sys.exit(show(cfg))
    if a.cmd == "dashboard":
        from pipeline import dashboard
        dashboard.serve(cfg, a.config, a.port)
        sys.exit(0)
    if a.cmd == "sync":
        sys.exit(sync(cfg))
    if a.cmd == "submit":
        board = make_board(cfg)
        if board:
            board.setup()
        item = asyncio.run(stages.Pipeline(cfg, board=board).submit(a.text, security=a.security, plan_only=a.plan_only))
        show(cfg)
        print(f"\nitem {item}: documents in {cfg.root / 'work' / item}")


if __name__ == "__main__":
    main()
