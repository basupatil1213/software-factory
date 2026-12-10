"""Tell you when an item needs you, is done or failed: a desktop notification and, if set, a Slack message.
A notification never stops the pipeline: every error is swallowed."""
import json
import os
import shutil
import subprocess
import sys
import urllib.request


def send(cfg, title: str, text: str) -> None:
    n = cfg.notify
    if n.get("desktop", True):
        _desktop(title, text)
    if (env := n.get("slack_webhook_env")) and (url := os.environ.get(env)):
        _slack(url, title, text)


def _desktop(title: str, text: str) -> None:
    try:
        if sys.platform == "darwin":
            q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
            subprocess.run(["osascript", "-e", f"display notification {q(text[:240])} with title {q(title[:80])}"],
                           capture_output=True, timeout=10)
        elif shutil.which("notify-send"):
            subprocess.run(["notify-send", title[:80], text[:240]], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _slack(url: str, title: str, text: str) -> None:
    try:
        req = urllib.request.Request(url, data=json.dumps({"text": f"*{title}*\n{text[:1500]}"}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10)
    except OSError:
        pass
