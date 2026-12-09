import argparse
import sys

from pipeline import config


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


def main() -> None:
    p = argparse.ArgumentParser(prog="factory")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="validate a project config and print each work type's path").add_argument("config")
    args = p.parse_args()
    sys.exit(check(args.config))


if __name__ == "__main__":
    main()
