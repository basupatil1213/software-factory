import argparse
import asyncio
import sys
from datetime import datetime

from pipeline import config, runner, stages, status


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


def init(cfg) -> int:
    status.init()
    print("ok   status tables ready")
    print(f"ok   App Knowledge {status.init_knowledge(cfg.knowledge_url, cfg.knowledge_home)}: {cfg.knowledge_url}")
    return 0


def knowledge(cfg, job: str, text: str = "") -> int:
    item = f"knowledge-{datetime.now():%Y%m%d-%H%M%S}"
    repos = "\n".join(f"- {r['name']} ({r['stack']}) at {cfg.root / r['path']}" for r in cfg.repos)
    prompt = f"Job: {job}\nRepos:\n{repos}\n" + (f"\nQuestion: {text}" if text else "")
    res = asyncio.run(runner.run_agent(cfg, item, "app-knowledge", prompt, worktree=cfg.root))
    print(res["text"])
    print(f"\n[{res['status']}, {res['turns']} turns, ${res['cost_usd'] or 0:.4f}]")
    return 0 if res["status"] == "ok" else 1


def show(cfg) -> int:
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
                        ("status", "list work items, their stage, rounds and cost")]:
        sub.add_parser(name, help=help_).add_argument("config")
    for name, help_ in [("ask", "ask App Knowledge a question"), ("submit", "send a request through the factory")]:
        s = sub.add_parser(name, help=help_)
        s.add_argument("config")
        s.add_argument("text")
    a = p.parse_args()
    if a.cmd == "check":
        sys.exit(check(a.config))
    cfg = config.load(a.config)
    if a.cmd == "init":
        sys.exit(init(cfg))
    if a.cmd == "bootstrap":
        sys.exit(knowledge(cfg, "Bootstrap"))
    if a.cmd == "ask":
        sys.exit(knowledge(cfg, "Answer", a.text))
    if a.cmd == "status":
        sys.exit(show(cfg))
    if a.cmd == "submit":
        item = asyncio.run(stages.Pipeline(cfg).submit(a.text))
        show(cfg)
        print(f"\nitem {item}: documents in {cfg.root / 'work' / item}")


if __name__ == "__main__":
    main()
