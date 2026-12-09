"""Moves one work item through the smallest loop:
Intake > Requirement > Plan > Build <> Review > QA (local) > merge.
Agents only think; the pipeline owns git, the test gate, merges and the status table."""
import fcntl
import re
import shlex
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

from pipeline import board as gh_board
from pipeline import runner, sandbox, status
from pipeline.config import Config

BUILDABLE = {"feature", "change"}  # other paths arrive in step 4


class Waiting(Exception):
    """The item needs you; the message is the question."""


class Failed(Exception):
    pass


# Agents can write into a worktree, so the pipeline's git never runs hooks or an fsmonitor from config there.
SAFE_GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*SAFE_GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def verdict(text: str) -> str:
    """The first non-empty line must be exactly `VERDICT: <word>`; a quoted verdict further down doesn't count."""
    first = next((line.strip() for line in (text or "").splitlines() if line.strip()), "")
    m = re.fullmatch(r"VERDICT:\s*(\w+)", first, re.I)
    return m[1].lower() if m else ""


def field(text: str, name: str) -> str | None:
    m = re.search(rf"^\W*{name}:\s*(.+?)\W*$", text or "", re.M | re.I)
    return m[1].strip() if m else None


class Pipeline:
    def __init__(self, cfg: Config, run=runner.run_agent, board=None):
        self.cfg, self.run, self.board, self.issues, self.worktrees = cfg, run, board, {}, {}

    def _stage(self, item: str, stage: str, **fields) -> None:
        status.update_item(item, stage=stage, **fields)
        self._board(item, "stage", stage)

    def _say(self, item: str, text: str) -> int | None:
        return self._board(item, "comment", text)

    def _board(self, item: str, call: str, *args):
        """The status table is the record; a board error (rate limit, network) is printed, never fatal."""
        if not (self.board and self.issues.get(item)):
            return None
        try:
            return getattr(self.board, call)(self.issues[item], *args)
        except Exception as e:
            print(f"warn board {call} for {item}: {type(e).__name__}: {getattr(e, 'stderr', '') or e}".strip())
            return None

    async def step(self, item: str, agent: str, prompt: str, to: str, suffix: str = "", **kw) -> str:
        res = await self.run(self.cfg, item, agent, prompt, **kw)
        text = res.get("text") or ""
        path = self.cfg.root / "work" / item / f"{agent}{suffix}.md"
        path.write_text(text)
        verdict_, rel = verdict(text) or field(text, "TYPE"), str(path.relative_to(self.cfg.root))
        hid = status.handoff(item, agent, to, verdict_, rel)
        if comment := self._say(item, gh_board.handoff_comment(agent, to, verdict_, rel, text)):
            status.set_comment(hid, comment)
        if res["status"] != "ok":
            raise Failed(f"{agent} stopped: {res['status']} {res.get('error') or ''}".strip())
        return text

    async def submit(self, request: str, issue: int | None = None) -> str | None:
        """Run a request. With a board, it gets an issue and card (or uses the issue it came from).
        None if that issue already has an item."""
        item = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
        if not status.create_item(item, "new", request[:80], "Intake", issue):
            return None
        (self.cfg.root / "work" / item).mkdir(parents=True, exist_ok=True)
        if self.board:
            try:
                if issue:
                    self.board.add(issue)
                else:
                    issue = self.board.open(request.splitlines()[0][:80], request)
            except Exception as e:
                print(f"warn board: no card for {item}: {type(e).__name__}: {getattr(e, 'stderr', '') or e}".strip())
            if issue:
                self.issues[item] = issue
                status.update_item(item, issue=issue)
                self._say(item, f"Factory item `{item}` started.")
                self._board(item, "stage", "Intake")
        try:
            await self._feature(item, request)
            self._stage(item, "Done", state="done")
            self._say(item, "Merged. Done.")
        except Waiting as w:
            self._stage(item, "Waiting on you", state="waiting", question=str(w))
            self._say(item, f"**Waiting on you.** {w}")
        except Exception as e:  # Failed, or anything unexpected: the item must not stay "running"
            reason = str(e) if isinstance(e, Failed) else f"{type(e).__name__}: {e}"
            status.update_item(item, stage="Failed", state="failed", question=reason[:500])
            self._stage(item, "Failed")
            self._say(item, f"**Failed.** {reason}")
            if item in self.worktrees:  # keep the branch for a look; drop the checkout
                repo, wt = self.worktrees.pop(item)
                subprocess.run([*SAFE_GIT, "-C", str(repo), "worktree", "remove", "--force", str(wt)], capture_output=True)
        return item

    async def _feature(self, item: str, request: str) -> None:
        card = await self.step(item, "intake", f"Request:\n{request}\n\nThis project's Company Knowledge: "
                               f"{self.cfg.root / 'company'}", "requirement-analyst")
        kind, title = (field(card, "TYPE") or "").lower(), field(card, "TITLE") or request[:60]
        status.update_item(item, type=kind or "unknown", title=title)
        for name in ("MISSING", "DUPLICATE"):
            if (v := field(card, name)) and v.lower() != "none":
                raise Waiting(f"Intake: {name.lower()}: {v}")
        if kind not in BUILDABLE:
            raise Waiting(f"Intake sorted this as {kind or 'unclear'}; only feature and change run in this version.")

        work, company = self.cfg.root / "work" / item, self.cfg.root / "company"
        ctx = f"Company Knowledge: {company} (vision doc: {company / 'vision.md'})"
        self._stage(item, "Requirement")
        notes = ""
        if self._on("vision-reviewer"):
            quick = await self.step(item, "vision-reviewer", f"Quick check.\n{ctx}\n\nRequest:\n{request}",
                                    "requirement-analyst", "-quick")
            if verdict(quick) == "stop":
                raise Waiting(f"Vision quick check says stop. Reasons: work/{item}/vision-reviewer-quick.md")
            notes += f"\nVision quick check ({verdict(quick) or 'no verdict'}): {work / 'vision-reviewer-quick.md'}"
        if (questions := field(card, "RESEARCH")) and questions.lower() != "none" and self._on("market-research"):
            await self.step(item, "market-research", f"{ctx}\nRequest:\n{request}\n\nQuestions:\n{questions}",
                            "requirement-analyst")
            notes += f"\nResearch brief: {work / 'market-research.md'}"
        docs, findings = "", ""
        for n in range(1, self.cfg.max_rounds + 1):
            r = f"-r{n}"
            req = await self.step(item, "requirement-analyst", f"Intake card:\n{card}\n\nRequest:\n{request}\n{ctx}{notes}" +
                                  (f"\n\nRevise {docs.splitlines()[0]} for these findings:\n{findings}" if findings else ""),
                                  "security-reviewer", r)
            if "BLOCKED:" in req:
                raise Waiting("Requirement: " + req.split("BLOCKED:", 1)[1].strip().splitlines()[0])
            docs = f"Requirement: {work / f'requirement-analyst{r}.md'}"
            if self._on("security-reviewer"):
                sec = await self.step(item, "security-reviewer", f"{docs}\n{ctx}", "vision-reviewer", r)
                if verdict(sec) == "blocked":
                    raise Waiting(f"Security reviewer blocked this requirement. Why: work/{item}/security-reviewer{r}.md")
                if verdict(sec) == "added":
                    docs += f"\nSecurity requirements (must also be met): {work / f'security-reviewer{r}.md'}"
            if not self._on("vision-reviewer"):
                break
            full = await self.step(item, "vision-reviewer", f"Full review.\n{docs}\n{ctx}", "tech-lead", r)
            v = verdict(full)
            if v == "fits":
                break
            if v != "trim":
                raise Waiting(f"Vision review: {v or 'no verdict'}. Why: work/{item}/vision-reviewer{r}.md")
            findings = full
        else:
            raise Waiting(f"No agreement on the requirement after {self.cfg.max_rounds} rounds. "
                          f"Last vision review: work/{item}/vision-reviewer-r{self.cfg.max_rounds}.md")

        self._stage(item, "Plan")
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos)
        plan = await self.step(item, "tech-lead", f"{docs}\n\nRepos:\n{repos}", "builder")
        name = field(plan, "REPO") if len(self.cfg.repos) > 1 else self.cfg.repos[0]["name"]
        repo = next((r for r in self.cfg.repos if r["name"] == name), None)
        if not repo:
            raise Waiting(f"Plan names repo {name!r}, which is not in the config.")
        await self._build(item, title, repo, docs)

    def _on(self, agent: str) -> bool:
        return self.cfg.agents[agent].on

    async def _build(self, item: str, title: str, repo: dict, req_docs: str) -> None:
        cfg, work = self.cfg, self.cfg.root / "work" / item
        path, test = cfg.root / repo["path"], repo["test"]
        base, branch, wt = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip(), f"factory/{item}", work / "worktree"
        git(path, "worktree", "add", "-q", "-b", branch, str(wt))
        self.worktrees[item] = (path, wt)
        # Read now, before any agent runs: an agent could rewrite wt/.git to point git somewhere else.
        wgit = ["--git-dir=" + (wt / ".git").read_text().split("gitdir:", 1)[1].strip(), f"--work-tree={wt}"]
        docs = f"{req_docs}\nPlan: {work / 'tech-lead.md'}"
        cache = sandbox.cache_dir(item)
        findings, rounds, last = "", 0, ""
        while True:
            if rounds >= cfg.max_rounds:
                raise Waiting(f"No agreement after {rounds} rounds. Last findings: {work.name}/{last}. "
                              "Options: give guidance, simplify the requirement, or stop.")
            rounds += 1
            status.update_item(item, rounds=rounds)
            r = f"-r{rounds}"
            self._stage(item, "Build")
            await self.step(item, "builder", f"{docs}\nTest command: {test}\n" +
                            (f"\nFix these findings, nothing else:\n{findings}" if findings else "Build the plan."),
                            "qa", r, worktree=wt, stack=repo["stack"], bash_extra=[test])
            self._commit(path, wgit, f"{item}: {title} (round {rounds})")
            # QA before review, so the reviewer also reads QA's tests: a test can rig the gate.
            self._stage(item, "QA")
            qa = await self.step(item, "qa", f"{req_docs}\n"
                                 f"Stage: {cfg.qa_stages[0]}\nTest command: {test}",
                                 "code-reviewer", r, worktree=wt, bash_extra=[test])
            self._commit(path, wgit, f"{item}: QA tests (round {rounds})")
            last = f"qa{r}.md"
            if verdict(qa) != "pass":
                findings = qa
                continue
            (work / f"diff{r}.patch").write_text(git(path, *wgit, "diff", f"{base}...HEAD"))
            review = await self.step(item, "code-reviewer", f"{docs}\nDiff: {work / f'diff{r}.patch'}",
                                     "pipeline", r, worktree=wt)
            last = f"code-reviewer{r}.md"
            if verdict(review) != "approve":
                findings = review
                continue
            gate = sandbox.run(shlex.split(test), wt, cache)
            (work / f"gate{r}.log").write_text(gate.stdout + gate.stderr)
            if gate.returncode == 0:
                break
            last = f"gate{r}.log"
            findings = f"Test command exit {gate.returncode}:\n{(gate.stdout + gate.stderr)[-3000:]}"
        self._merge(item, path, base, branch, title)
        git(path, "worktree", "remove", "--force", str(wt))
        self.worktrees.pop(item, None)
        status.handoff(item, "pipeline", "done", "merged", None)
        try:  # keep App Knowledge current; the merge stands even if this fails
            await self.step(item, "app-knowledge", f"Job: Record\nMerged into {repo['name']} ({path}): {title}\n"
                            f"Change: {work / f'diff{r}.patch'}\n{req_docs}", "done", worktree=cfg.root)
        except Exception as e:
            print(f"warn App Knowledge did not record {item}: {e}")

    @staticmethod
    def _merge(item: str, path: Path, base: str, branch: str, title: str) -> None:
        """Merge into your checkout only if it is still on the base branch with no uncommitted changes."""
        lock = Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()) / "factory-merge.lock"
        with lock.open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)  # one merge per repo at a time
            now = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
            if now != base or git(path, "status", "--porcelain", "--untracked-files=no"):
                raise Waiting(f"Ready to merge {branch}, but {path} is on {now} or has uncommitted changes. "
                              f"Switch it to {base} with a clean tree, then merge {branch} yourself.")
            try:
                git(path, "merge", "--no-ff", "-q", branch, "-m", f"Merge {item}: {title}")
            except subprocess.CalledProcessError as e:
                subprocess.run([*SAFE_GIT, "-C", str(path), "merge", "--abort"], capture_output=True)
                raise Failed(f"merge of {branch} into {base} conflicted; your checkout is unchanged. {e.stderr.strip()}")

    @staticmethod
    def _commit(path: Path, wgit: list[str], message: str) -> None:
        git(path, *wgit, "add", "-A")
        if git(path, *wgit, "status", "--porcelain"):
            git(path, *wgit, "commit", "-q", "-m", message)
