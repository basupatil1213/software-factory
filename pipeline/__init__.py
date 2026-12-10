import os

from pathlib import Path

# The agents, stacks and skills: inside the package when installed, beside it in a checkout.
_here = Path(__file__).resolve().parent
FACTORY_DIR = _here / "factory" if (_here / "factory").is_dir() else _here.parent / "factory"

if os.name == "nt":  # agents run code they write, and native Windows has no OS sandbox for it
    raise SystemExit("The factory runs on macOS and Linux. On Windows, run it inside WSL2: see docs/setup.md.")
