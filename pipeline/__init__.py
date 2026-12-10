import os

if os.name == "nt":  # agents run code they write, and native Windows has no OS sandbox for it
    raise SystemExit("The factory runs on macOS and Linux. On Windows, run it inside WSL2: see docs/setup.md.")
