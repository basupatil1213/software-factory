"""Moves one work item through the smallest loop:
Intake > Requirement > Plan > Build <> Review > QA (local) > merge.
Agents only think; the pipeline owns git, the test gate, merges and the status table."""
import os
import re
import shlex
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

from pipeline import board as gh_board
from pipeline import runner, status
from pipeline.config import Config

BUILDABLE = {"feature", "change"}  # other paths arrive in step 4


class Waiting(Exception):
    """The item needs you; the message is the question."""


class Failed(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def field(text: str, name: str) -> str | None:
    m = re.search(rf"^\W*{name}:\s*(.+?)\W*$", text or "", re.M | re.I)
    return m[1].strip() if m else None


class Pipeline:
    def __init__(self, cfg: Config, run=runner.run_agent, board=None):
        self.cfg, self.run, self.board, self.issues = cfg, run, board, {}

    def _stage(self, item: str, stage: str, **fields) -> None:
        status.update_item(item, stage=stage, **fields)
        if self.board:
            self.board.stage(self.issues[item], stage)

    def _say(self, item: str, text: str) -> int | None:
        return self.board.comment(self.issues[item], text) if self.board else None

    async def step(self, item: str, agent: str, prompt: str, to: str, suffix: str = "", **kw) -> str:
        res = await self.run(self.cfg, item, agent, prompt, **kw)
        text = res.get("text") or ""
        path = self.cfg.root / "work" / item / f"{agent}{suffix}.md"
        path.write_text(text)
        verdict, rel = field(text, "VERDICT") or field(text, "TYPE"), str(path.relative_to(self.cfg.root))
        hid = status.handoff(item, agent, to, verdict, rel)
        if comment := self._say(item, gh_board.handoff_comment(agent, to, verdict, rel, text)):
            status.set_comment(hid, comment)
        if res["status"] != "ok":
            raise Failed(f"{agent} stopped: {res['status']} {res.get('error') or ''}".strip())
        return text

    async def submit(self, request: str, issue: int | None = None) -> str:
        """Run a request. With a board, it gets an issue and card (or uses the issue it came from)."""
        item = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
        status.create_item(item, "new", request[:80], "Intake")
        (self.cfg.root / "work" / item).mkdir(parents=True, exist_ok=True)
        if self.board:
            if issue:
                self.board.add(issue)
            else:
                issue = self.board.open(request.splitlines()[0][:80], request)
            self.issues[item] = issue
            status.update_item(item, issue=issue)
            self._say(item, f"Factory item `{item}` started.")
            self.board.stage(issue, "Intake")
        try:
            await self._feature(item, request)
            self._stage(item, "Done", state="done")
            self._say(item, "Merged. Done.")
        except Waiting as w:
            self._stage(item, "Waiting on you", state="waiting", question=str(w))
            self._say(item, f"**Waiting on you.** {w}")
        except Failed as f:
            self._stage(item, "Failed", state="failed", question=str(f))
            self._say(item, f"**Failed.** {f}")
        return item

    async def _feature(self, item: str, request: str) -> None:
        card = await self.step(item, "intake", f"Request:\n{request}", "requirement-analyst")
        kind, title = (field(card, "TYPE") or "").lower(), field(card, "TITLE") or request[:60]
        status.update_item(item, type=kind or "unknown", title=title)
        for name in ("MISSING", "DUPLICATE"):
            if (v := field(card, name)) and v.lower() != "none":
                raise Waiting(f"Intake: {name.lower()}: {v}")
        if kind not in BUILDABLE:
            raise Waiting(f"Intake sorted this as {kind or 'unclear'}; only feature and change run in this version.")

        self._stage(item, "Requirement")
        req = await self.step(item, "requirement-analyst", f"Intake card:\n{card}\n\nRequest:\n{request}", "tech-lead")
        if "BLOCKED:" in req:
            raise Waiting("Requirement: " + req.split("BLOCKED:", 1)[1].strip().splitlines()[0])

        self._stage(item, "Plan")
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos)
        plan = await self.step(item, "tech-lead", f"Requirement:\n{req}\n\nRepos:\n{repos}", "builder")
        name = field(plan, "REPO") if len(self.cfg.repos) > 1 else self.cfg.repos[0]["name"]
        repo = next((r for r in self.cfg.repos if r["name"] == name), None)
        if not repo:
            raise Waiting(f"Plan names repo {name!r}, which is not in the config.")
        await self._build(item, title, repo)

    async def _build(self, item: str, title: str, repo: dict) -> None:
        cfg, work = self.cfg, self.cfg.root / "work" / item
        path, test = cfg.root / repo["path"], repo["test"]
        base, branch, wt = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip(), f"factory/{item}", work / "worktree"
        git(path, "worktree", "add", "-q", "-b", branch, str(wt))
        docs = f"Requirement: {work / 'requirement-analyst.md'}\nPlan: {work / 'tech-lead.md'}"
        findings, rounds, last = "", 0, ""
        self._stage(item, "Build")
        while True:
            if rounds >= cfg.max_rounds:
                raise Waiting(f"No agreement after {rounds} rounds. Last findings: {work.name}/{last}. "
                              "Options: give guidance, simplify the requirement, or stop.")
            rounds += 1
            status.update_item(item, rounds=rounds)
            r = f"-r{rounds}"
            await self.step(item, "builder", f"{docs}\nTest command: {test}\n" +
                            (f"\nFix these findings, nothing else:\n{findings}" if findings else "Build the plan."),
                            "code-reviewer", r, worktree=wt, stack=repo["stack"], bash_extra=[test])
            self._commit(wt, f"{item}: {title} (round {rounds})")
            (work / f"diff{r}.patch").write_text(git(wt, "diff", f"{base}...HEAD"))
            review = await self.step(item, "code-reviewer", f"{docs}\nDiff: {work / f'diff{r}.patch'}",
                                     "qa", r, worktree=wt)
            last = f"code-reviewer{r}.md"
            if (field(review, "VERDICT") or "").lower() != "approve":
                findings = review
                continue
            self._stage(item, "QA")
            qa = await self.step(item, "qa", f"Requirement: {work / 'requirement-analyst.md'}\n"
                                 f"Stage: {cfg.qa_stages[0]}\nTest command: {test}",
                                 "pipeline", r, worktree=wt, bash_extra=[test])
            self._commit(wt, f"{item}: QA tests (round {rounds})")
            clean = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}  # not the factory's own venv
            gate = subprocess.run(shlex.split(test), cwd=wt, capture_output=True, text=True, env=clean)
            (work / f"gate{r}.log").write_text(gate.stdout + gate.stderr)
            last = f"qa{r}.md"
            if (field(qa, "VERDICT") or "").lower() == "pass" and gate.returncode == 0:
                break
            findings = f"{qa}\n\nTest command exit {gate.returncode}:\n{(gate.stdout + gate.stderr)[-3000:]}"
            self._stage(item, "Build")
        git(path, "merge", "--no-ff", "-q", branch, "-m", f"Merge {item}: {title}")
        git(path, "worktree", "remove", "--force", str(wt))
        status.handoff(item, "pipeline", "done", "merged", None)

    @staticmethod
    def _commit(wt: Path, message: str) -> None:
        git(wt, "add", "-A")
        if git(wt, "status", "--porcelain"):
            git(wt, "commit", "-q", "-m", message)
