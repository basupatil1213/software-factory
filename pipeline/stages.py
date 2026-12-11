"""Moves one work item through the smallest loop:
Intake > Requirement > Plan > Build <> Review > QA (local) > merge.
Agents only think; the pipeline owns git, the test gate, merges and the status table."""
import asyncio
import fcntl
import getpass
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from pipeline import board as gh_board
from pipeline import notify, runner, sandbox, status
from pipeline import config
from pipeline.config import Config

BUILDABLE = {"feature", "change"}  # bugs take their own path: _bug


class Waiting(Exception):
    """The item needs you; the message is the question."""


class Interrupted(Exception):
    """An agent was cut off part way; the item can resume from its saved place."""


class Failed(Exception):
    pass


# Agents can write into a worktree, so the pipeline's git never runs hooks or an fsmonitor from config there.
SAFE_GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*SAFE_GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def verdict(text: str) -> str:
    """Exactly one `VERDICT: <word>` line among the first three non-empty lines. Agents sometimes open with a
    sentence; a verdict quoted further down doesn't count, and two verdicts up top count as none."""
    top = [line.strip() for line in (text or "").splitlines() if line.strip()][:3]
    found = [m[1].lower() for line in top if (m := re.fullmatch(r"VERDICT:\s*(\w+)", line, re.I))]
    return found[0] if len(found) == 1 else ""


def empty(value: str | None) -> bool:
    """A none-or-detail field that says none: "none", or "none (search only reads)", "None. Nothing stored"."""
    return not value or re.match(r"none\b", value.strip(), re.I) is not None


def field(text: str, name: str) -> str | None:
    m = re.search(rf"^\W*{name}:\s*(.+?)\W*$", text or "", re.M | re.I)
    return m[1].strip() if m else None


class Pipeline:
    def __init__(self, cfg: Config, run=runner.run_agent, board=None):
        self.cfg, self.run, self.board, self.issues, self.worktrees = cfg, run, board, {}, {}
        self.counters = {}  # item -> {name: last round number used in this run}
        self.owner = owner()

    def _stage(self, item: str, stage: str, **fields) -> None:
        status.update_item(item, stage=stage, **fields)
        self._board(item, "stage", stage)

    def _say(self, item: str, text: str, public: str | None = None) -> int | None:
        """A comment on the item's issue. A security item's details stay off the board: it posts `public`, if any."""
        if self._load(item).get("quiet"):
            if not public:
                return None
            text = public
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
        path = self.cfg.root / "work" / item / f"{agent}{suffix}.md"
        done = hashlib.sha256(f"{agent}\n{prompt}".encode()).hexdigest()[:16]
        if self._finished(item, agent, prompt, suffix):
            return path.read_text()
        status.update_item(item, step=f"{agent}{suffix}", step_since=datetime.now().astimezone())
        try:
            res = await self.run(self.cfg, item, agent, prompt, **kw)
        finally:
            status.update_item(item, step=None, step_since=None)
        text = res.get("text") or ""
        path.write_text(text)
        verdict_, rel = verdict(text) or field(text, "TYPE"), str(path.relative_to(self.cfg.root))
        quiet = self._load(item).get("quiet")
        hid = status.handoff(item, agent, to, verdict_, rel, None if quiet else summary(text))
        if comment := self._say(item, gh_board.handoff_comment(agent, to, verdict_, rel, text),
                                f"**{agent} → {to}**" + (f" · `{verdict_}`" if verdict_ else "")):
            status.set_comment(hid, comment)
        if res["status"] == "timeout":
            raise Interrupted(f"{agent}: {res.get('error')}")
        if res["status"] != "ok":
            raise Failed(f"{agent} stopped: {res['status']} {res.get('error') or ''}".strip())
        self._save(item, steps=self._load(item).get("steps", {}) | {path.stem: done})
        return text

    def _finished(self, item: str, agent: str, prompt: str, suffix: str = "") -> bool:
        """Progress: a step that already finished with this same prompt is not run again; its saved output is used."""
        path = self.cfg.root / "work" / item / f"{agent}{suffix}.md"
        done = hashlib.sha256(f"{agent}\n{prompt}".encode()).hexdigest()[:16]
        return path.exists() and self._load(item).get("steps", {}).get(path.stem) == done

    def _begin(self, item: str, kind: str, note: str) -> None:
        """Start a run of the item: where it starts, and the round numbers it starts from, so a replay
        after an interruption takes the same path and finds each finished step under the same name."""
        numbers = {}
        for p in (self.cfg.root / "work" / item).glob("*.md"):
            if m := re.fullmatch(r"(.+?)-(r|gate)(\d+)", p.stem):
                key = m[1] if m[2] == "r" else f"{m[1]}-gate"
                numbers[key] = max(numbers.get(key, 0), int(m[3]))
        st = self._load(item)
        self._save(item, entry={"kind": kind, "note": note}, numbers=numbers, steps={},
                   rounds_base=status.item(item)["rounds"], entry_approved=st.get("approved", {}))
        self.counters.pop(item, None)

    def _next(self, item: str, key: str) -> int:
        c = self.counters.setdefault(item, {})
        c[key] = c.get(key, self._load(item).get("numbers", {}).get(key, 0)) + 1
        return c[key]

    def _entry(self, item: str, kind: str, note: str):
        st = self._load(item)
        if kind == "merge":
            return self._finish(item)
        if kind == "build":
            return self._build(item, st["title"], _slice(st, self.cfg.root / "work" / item / "worktree")["repos"],
                               st["req_docs"], guidance=note, plan=st.get("plan"), seed=st.get("seed"))
        if kind == "diagnose":  # a security issue past its triage
            return self._bug(item, st["title"], f"{st['request']}\n\n{note}".strip(), st["card"])
        if kind == "red":  # the base's tests already failed; the answer says whether that is the bug
            return self._red_again(item, note)
        if kind == "fix":  # the bug is diagnosed and its failing test proven
            return self._fix(item, note)
        if kind == "solution":  # approved tracks are kept; the rest runs again with the answer
            return self._design_plan_build(item, st["title"], f"{st['docs']}\n\n{note}".strip())
        return self._feature(item, f"{st.get('request') or status.item(item)['title']}\n\n{note}".strip())

    async def submit(self, request: str, issue: int | None = None, security: bool = False,
                     plan_only: bool = False) -> str | None:
        """Run a request. With a board, it gets an issue and card (or uses the issue it came from).
        None if that issue already has an item. plan_only: wait once the plan is ready; "build" carries on."""
        item = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
        if not status.create_item(item, "new", "Security issue" if security else request[:80], "Intake", issue,
                                  self.owner, self.cfg.project):
            return None
        status.remember(self.owner, git_name())
        (self.cfg.root / "work" / item).mkdir(parents=True, exist_ok=True)
        if security:
            self._save(item, quiet=True, security=True)
        if self.board:
            try:
                if issue:
                    self.board.add(issue)
                else:
                    issue = (self.board.open("Security issue", f"Details are kept off the board. Item `{item}`.")
                             if security else self.board.open(request.splitlines()[0][:80], request))
            except Exception as e:
                print(f"warn board: no card for {item}: {type(e).__name__}: {getattr(e, 'stderr', '') or e}".strip())
            if issue:
                self.issues[item] = issue
                status.update_item(item, issue=issue)
                self._say(item, f"Factory item `{item}` started.", f"Factory item `{item}` started.")
                self._board(item, "stage", "Intake")
        self._save(item, request=request, plan_only=plan_only)
        self._begin(item, "feature", "")
        await self._run(item, self._feature(item, request))
        return item

    def stop(self, item: str) -> None:
        """End a waiting or interrupted item: nothing merges or pushes. Its branches stay for a look."""
        row = status.item(item)
        if row["state"] not in ("waiting", "interrupted"):
            raise ValueError(f"{item} is {row['state']}: only a waiting or interrupted item can be stopped")
        st = self._load(item)
        for repo in st.get("repos") or []:
            if b := (st.get("built") or {}).get(repo["name"]):
                subprocess.run([*SAFE_GIT, "-C", str(self.cfg.root / repo["path"]), "worktree", "remove", "--force",
                                b["worktree"]], capture_output=True)
        status.update_item(item, stage="Failed", state="stopped", question="Stopped by you.")
        self._stage(item, "Failed")
        self._say(item, "**Stopped by you.** Nothing was merged or pushed.", "**Stopped by you.**")

    async def resume(self, item: str, answer: str = "") -> None:
        """Carry on a waiting item with your answer, or an interrupted one, from where it stopped.
        The answer "stop" ends it instead."""
        if answer.strip().lower().rstrip(".!") == "stop":
            return self.stop(item)
        row = status.item(item)
        if row["state"] not in ("waiting", "interrupted") or (row["state"] == "waiting" and not answer):
            raise ValueError(f"{item} is {row['state']}: only a waiting item (with an answer) or an interrupted one resumes")
        if row.get("issue"):
            self.issues[item] = row["issue"]
        st = self._load(item)
        if row["state"] == "interrupted" and not answer and st.get("entry"):
            kind, note = st["entry"]["kind"], st["entry"]["note"]  # replay the same run; finished steps are reused
        else:
            kind = st.get("phase") if st.get("phase") in ("merge", "build", "solution", "fix", "diagnose", "red") else "feature"
            note = f"Owner's answer to \"{row['question']}\": {answer}" if answer else ""
            self._begin(item, kind, note)
        work = self._entry(item, kind, note)
        status.update_item(item, state="running", question=None)
        self._say(item, f"Resumed with your answer: {answer}" if answer else "Resumed after an interruption.", "Resumed.")
        await self._run(item, work)

    def _notify(self, item: str, what: str, text: str) -> None:
        """A security item's details stay on this machine's dashboard: Slack and the desktop get no details."""
        title = status.item(item)["title"]
        if self._load(item).get("quiet"):
            text = "Details are in the dashboard."
        notify.send(self.cfg, f"{what}: {title}", text)

    def _save(self, item: str, **fields) -> None:
        """Where the item is, so it can resume: work/<item>/state.json."""
        p = self.cfg.root / "work" / item / "state.json"
        p.write_text(json.dumps(self._load(item) | fields, indent=1))

    def _load(self, item: str) -> dict:
        p = self.cfg.root / "work" / item / "state.json"
        return json.loads(p.read_text()) if p.exists() else {}

    async def _run(self, item: str, work) -> None:
        status.update_item(item, pid=os.getpid(), host=socket.gethostname())
        try:
            await work
            self._stage(item, "Done", state="done")
            done = self._load(item).get("finished", "Merged. Done.")
            self._say(item, done, done)
            self._notify(item, "Done", done)
        except Waiting as w:
            self._stage(item, "Waiting on you", state="waiting", question=str(w))
            self._say(item, f"**Waiting on you.** {w}",
                      "**Waiting on you.** The question is in `factory status`: security details stay off the board.")
            self._notify(item, "Waiting on you", str(w))
        except Interrupted as e:  # keep the worktree and the saved place; resume carries on
            status.update_item(item, state="interrupted", question=f"{status.INTERRUPTED} ({e})"[:500])
            self._say(item, f"**Interrupted.** {e}. It carries on with resume or the next sync.",
                      "**Interrupted.** It carries on with resume or the next sync.")
        except Exception as e:
            if not isinstance(e, Failed):  # a crash (SDK, network, a bug here): keep the work, resume carries on
                reason = f"{type(e).__name__}: {e}"
                status.update_item(item, state="interrupted", question=f"{status.INTERRUPTED} ({reason})"[:500])
                self._say(item, f"**Interrupted** by an error: {reason}. Resume carries on from the last finished step.",
                          "**Interrupted** by an error. Resume carries on from the last finished step.")
                self._notify(item, "Interrupted", reason)
                return
            reason = str(e)
            status.update_item(item, stage="Failed", state="failed", question=reason[:500])
            self._stage(item, "Failed")
            self._say(item, f"**Failed.** {reason}", "**Failed.** The reason is in `factory status`.")
            self._notify(item, "Failed", reason)
            for repo, wt in self.worktrees.pop(item, []):  # keep the branches for a look; drop the checkouts
                subprocess.run([*SAFE_GIT, "-C", str(repo), "worktree", "remove", "--force", str(wt)], capture_output=True)

    async def _feature(self, item: str, request: str) -> None:
        repos = "\n".join(f"- {r['name']} ({r['stack']})" for r in self.cfg.repos)
        card = await self.step(item, "intake", f"Request:\n{request}\n\nThis project's Company Knowledge: "
                               f"{self.cfg.root / 'company'}\nIts repos (the knowledge store may not know them all "
                               f"yet):\n{repos}\n\nWork in flight now, yours and your team's:\n"
                               f"{status.team_text(self.cfg.project, skip=item)}", "requirement-analyst")
        kind, title = (field(card, "TYPE") or "").lower(), field(card, "TITLE") or request[:60]
        if self._load(item).get("security"):
            kind = "security"
        if kind == "security" and not self._load(item).get("quiet"):
            self._save(item, quiet=True)
            if self.issues.get(item):
                print(f"warn {item} is a security issue and its report is on issue #{self.issues[item]}: "
                      "consider hiding it. Next time use: factory submit --security")
        status.update_item(item, type=kind or "unknown", title="Security issue" if kind == "security" else title)
        for name in ("MISSING", "DUPLICATE"):
            if not empty(v := field(card, name)):
                raise Waiting(f"Intake: {name.lower()}: {v}")
        if kind == "security":
            return await self._security(item, title, request, card)
        if kind == "bug":
            return await self._bug(item, title, request, card)
        if kind not in BUILDABLE:
            raise Waiting(f"Intake sorted this as {kind or 'unclear'}; only feature, change and bug run in this version.")

        work, company = self.cfg.root / "work" / item, self.cfg.root / "company"
        ctx = (f"Company Knowledge: {company} (vision doc: {company / 'vision.md'})\nRepos:\n" +
               "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos))
        self._stage(item, "Requirement")
        notes = ""
        if self._on("vision-reviewer"):
            quick = await self.step(item, "vision-reviewer", f"Quick check.\n{ctx}\n\nRequest:\n{request}",
                                    "requirement-analyst", "-quick")
            if verdict(quick) == "stop":
                raise Waiting(f"Vision quick check says stop. Reasons: work/{item}/vision-reviewer-quick.md")
            notes += f"\nVision quick check ({verdict(quick) or 'no verdict'}): {work / 'vision-reviewer-quick.md'}"
        if not empty(questions := field(card, "RESEARCH")) and self._on("market-research"):
            await self.step(item, "market-research", f"{ctx}\nRequest:\n{request}\n\nQuestions:\n{questions}",
                            "requirement-analyst")
            notes += f"\nResearch brief: {work / 'market-research.md'}"
            await self._record(item, "-research", f"Research brief for '{title}': {work / 'market-research.md'}")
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
                sec = await self.step(item, "security-reviewer", f"Requirement check.\n{docs}\n{ctx}\n\nRequest:\n{request}",
                                      "vision-reviewer", r)
                if verdict(sec) == "blocked":
                    raise Waiting(f"Security reviewer blocked this requirement. Why: work/{item}/security-reviewer{r}.md")
                if verdict(sec) == "added":
                    docs += f"\nSecurity requirements (must also be met): {work / f'security-reviewer{r}.md'}"
            if not self._on("vision-reviewer"):
                break
            full = await self.step(item, "vision-reviewer", f"Full review.\n{docs}\n{ctx}\n\nRequest:\n{request}",
                                   "tech-lead", r)
            v = verdict(full)
            if v == "fits":
                break
            if v != "trim":
                raise Waiting(f"Vision review: {v or 'no verdict'}. Why: work/{item}/vision-reviewer{r}.md")
            findings = full
        else:
            raise Waiting(f"No agreement on the requirement after {self.cfg.max_rounds} rounds. "
                          f"Last vision review: work/{item}/vision-reviewer-r{self.cfg.max_rounds}.md")

        docs = f"{docs}\n{ctx}{notes}"
        self._save(item, phase="solution", title=title, docs=docs)
        await self._design_plan_build(item, title, docs)

    async def _design_plan_build(self, item: str, title: str, docs: str) -> None:
        await self._plan_and_build(item, title, await self._solution_and_design(item, docs))

    async def _security(self, item: str, title: str, request: str, card: str) -> None:
        """A reported hole: the Security Reviewer first, then the bug path held to its brief."""
        work = self.cfg.root / "work" / item
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos)
        self._stage(item, "Trust")
        brief = await self.step(item, "security-reviewer", f"Security issue.\nReport:\n{request}\n\n"
                                f"Intake card:\n{card}\n\nRepos:\n{repos}", "bug-investigator", "-triage")
        path = work / "security-reviewer-triage.md"
        self._save(item, phase="diagnose", title=title, request=request, card=card, security_brief=str(path))
        v = verdict(brief)
        if v == "none":
            raise Waiting(f"The Security Reviewer finds no real risk. Why: work/{item}/{path.name}. "
                          "Answer to fix it anyway, or stop.")
        if v == "contain":
            raise Waiting(f"Contain this now, before the fix: the steps are under \"Contain now\" in "
                          f"work/{item}/{path.name}. Answer once they are done, and the fix starts.")
        if v != "confirmed":
            raise Waiting(f"The security triage gave no verdict. Read work/{item}/{path.name}, then answer.")
        await self._bug(item, title, request, card)

    async def _bug(self, item: str, title: str, request: str, card: str) -> None:
        """Diagnose: root cause and a failing test, proven to fail on today's code. Then the fix."""
        work, known = self.cfg.root / "work" / item, {r["name"]: r for r in self.cfg.repos}
        tests = work / "failing-test"
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}, test command: {r['test']}"
                          for r in self.cfg.repos)
        self._stage(item, "Diagnose")
        note = ""
        for _ in range(self.cfg.max_rounds):
            r = f"-r{self._next(item, 'bug-investigator')}"
            brief = self._load(item).get("security_brief")
            prompt = (f"Bug report:\n{request}\n\nIntake card:\n{card}\n\nRepos:\n{repos}\n" +
                      (f"Security brief, read it first: {brief}\n" if brief else "") +
                      f"Failing-test folder (empty; write the test again each round): {tests}\n"
                      f"Run git in a repo as git -C <repo path> ...{note}")
            if not self._finished(item, "bug-investigator", prompt, r):  # every file in it lands in the repo
                shutil.rmtree(tests, ignore_errors=True)
            diag = await self.step(item, "bug-investigator", prompt, "builder", r)
            if not empty(v := field(diag, "MISSING")):
                raise Waiting(f"The Bug Investigator needs one detail: {v}")
            names = [n.strip() for n in (field(diag, "REPOS") or "").split(",") if n.strip().lower() not in ("", "none")]
            if not names or [n for n in names if n not in known]:
                raise Waiting(f"No root cause in a known repo (REPOS: {field(diag, 'REPOS')}; the config has "
                              f"{', '.join(known)}). Diagnosis: work/{item}/bug-investigator{r}.md")
            self._save(item, phase="red", title=title, request=request, card=card, red_round=r, bug_repos=names)
            if not (problem := self._red(item, tests, {n: known[n] for n in names}, r)):
                break
            note = f"\n\nYour last failing test did not prove the bug. Write a better test; do not touch the code:\n{problem}"
        else:
            raise Waiting(f"No failing test proved the bug in {self.cfg.max_rounds} rounds. Last diagnosis: "
                          f"work/{item}/bug-investigator{r}.md. Add a detail to the report, or stop.")
        await self._proven(item, title, request, diag, r, names)

    async def _proven(self, item: str, title: str, request: str, diag: str, r: str, names: list[str]) -> None:
        """The bug is proven: save the diagnosis, stop for data or design causes, then fix."""
        work = self.cfg.root / "work" / item
        self._save(item, phase="fix", title=title, request=request, diagnosis=str(work / f"bug-investigator{r}.md"),
                   bug_repos=names)
        if not empty(v := field(diag, "DATA")):
            raise Waiting(f"Stored data went wrong: {v}. Repairing data is yours. Answer to go ahead with the "
                          "code fix, or stop.")
        if (field(diag, "ROUTE") or "fix").lower().startswith("design"):
            raise Waiting(f"The cause is in the design, so a code fix may only hide it: {field(diag, 'CAUSE')}. "
                          "Answer to fix it in code anyway, or submit it as a change.")
        await self._fix(item, "")

    def _red(self, item: str, tests: Path, repos: dict[str, dict], r: str, already_red: bool = False) -> str | None:
        """The investigator's test must fail on today's code, where the repo's tests pass without it.
        None when it does; else what went wrong, for the investigator. already_red: you said the report is
        about tests that already fail, so their failure is the proof."""
        work, cache = self.cfg.root / "work" / item, sandbox.cache_dir(item)
        have = sorted(d.name for d in tests.iterdir() if d.is_dir()) if tests.is_dir() else []
        if not have:
            return "There is no test in the failing-test folder."
        if extra := [n for n in have if n not in repos]:
            return f"Tests in {', '.join(extra)}, which the fix does not change. Put the test in a repo the fix changes."
        for name in have:
            repo, wt = repos[name], work / f"red-{name}"
            path = self.cfg.root / repo["path"]
            if wt.exists():  # left by a run that was cut off
                subprocess.run([*SAFE_GIT, "-C", str(path), "worktree", "remove", "--force", str(wt)], capture_output=True)
            git(path, "worktree", "add", "-q", "--detach", str(wt))
            try:
                cmd = shlex.split(repo["test"])
                # Today's code, before any agent file is copied in: network is allowed so it can install packages.
                before = sandbox.run(cmd, wt, cache, network=True, docker=self.cfg.docker)
                (work / f"red-{name}{r}-before.log").write_text(before.stdout + before.stderr)
                if before.returncode != 0 and not already_red:
                    raise Waiting(f"{name}'s tests already fail on {git(path, 'rev-parse', '--abbrev-ref', 'HEAD').strip()} "
                                  f"without the new test. If this report is about those failing tests, answer "
                                  f"\"already red\": their failure is the proof, and the fix must make every test "
                                  f"pass. Otherwise fix them first, or stop. Output: work/{item}/red-{name}{r}-before.log")
                if problem := _copy_tests(tests / name, wt):
                    return problem
                after = sandbox.run(cmd, wt, cache, docker=self.cfg.docker)
                (work / f"red-{name}{r}.log").write_text(after.stdout + after.stderr)
                if after.returncode == 0:
                    return (f"{name}: the test command passes with your test in place, so it does not show the bug.\n"
                            f"{(after.stdout + after.stderr)[-2000:]}")
            finally:
                git(path, "worktree", "remove", "--force", str(wt))
        return None

    async def _red_again(self, item: str, note: str) -> None:
        st, work = self._load(item), self.cfg.root / "work" / item
        if "already red" not in note.lower():  # anything else: the investigator looks again with your answer
            return await self._bug(item, st["title"], f"{st['request']}\n\n{note}".strip(), st["card"])
        known, r, names = {x["name"]: x for x in self.cfg.repos}, st["red_round"], st["bug_repos"]
        self._stage(item, "Diagnose")
        if problem := self._red(item, work / "failing-test", {n: known[n] for n in names}, r, already_red=True):
            raise Waiting(f"The failing test still did not prove the bug: {problem[:500]}")
        await self._proven(item, st["title"], st["request"], (work / f"bug-investigator{r}.md").read_text(), r, names)

    async def _fix(self, item: str, note: str) -> None:
        """Fix a diagnosed bug: a security check first if it is a security bug, the Tech Lead when the fix
        spans repos, then the build with the failing test already in place."""
        st, work = self._load(item), self.cfg.root / "work" / item
        known = {r["name"]: r for r in self.cfg.repos}
        docs = (f"Bug report:\n{st['request']}\nDiagnosis (root cause and fix proposal): {st['diagnosis']}\n"
                f"Failing test: {work / 'failing-test'}. It is already in the repo. Make it pass; never change it.")
        if note:
            docs += f"\n{note}"
        diag = Path(st["diagnosis"]).read_text()
        if st.get("security_brief"):
            docs += f"\nSecurity requirements (must also be met): {st['security_brief']}, \"The fix must guarantee\""
        elif (field(diag, "SECURITY") or "no").lower().startswith("yes") and self._on("security-reviewer"):
            self._stage(item, "Trust")
            sec = await self.step(item, "security-reviewer", f"Requirement check. This is a security bug.\n{docs}",
                                  "builder", "-bug")
            if verdict(sec) == "blocked":
                raise Waiting(f"The Security Reviewer blocked this fix. Why: work/{item}/security-reviewer-bug.md")
            if verdict(sec) == "added":
                docs += f"\nSecurity requirements (must also be met): {work / 'security-reviewer-bug.md'}"
        if len(st["bug_repos"]) > 1:
            return await self._plan_and_build(item, st["title"], docs, seed=work / "failing-test")
        await self._build(item, st["title"], [known[st["bug_repos"][0]]], docs,
                          plan=st["diagnosis"], seed=work / "failing-test")

    async def _plan_and_build(self, item: str, title: str, docs: str, seed: Path | None = None) -> None:
        self._stage(item, "Plan")
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos)
        plan = await self.step(item, "tech-lead", f"{docs}\n\nRepos:\n{repos}", "builder")
        if len(self.cfg.repos) == 1:
            names = [self.cfg.repos[0]["name"]]
        else:
            names = [n.strip() for n in (field(plan, "REPOS") or field(plan, "REPO") or "").split(",") if n.strip()]
        known = {r["name"]: r for r in self.cfg.repos}
        if not names or (bad := [n for n in names if n not in known]):
            raise Waiting(f"Plan names repos {names or 'none'}; the config has {', '.join(known)}.")
        if self._load(item).get("plan_only"):  # answering resumes at the build, with this plan
            plan_path = self.cfg.root / "work" / item / "tech-lead.md"
            self._save(item, phase="build", title=title, repos=[known[n] for n in names], req_docs=docs,
                       plan=str(plan_path), seed=str(seed) if seed else None)
            raise Waiting(f"Plan ready: work/{item}/tech-lead.md. Answer \"build\" to build it, or \"stop\".")
        await self._build(item, title, [known[n] for n in names], docs, seed=seed)

    async def _solution_and_design(self, item: str, docs: str) -> str:
        """Solution and design tracks in parallel, then the trust gate. Returns docs plus the approved designs."""
        work, tracks = self.cfg.root / "work" / item, {}
        done = {k: Path(v) for k, v in self._load(item).get("entry_approved", {}).items()}
        (work / "design").mkdir(exist_ok=True)
        if self._on("solution-architect"):
            tracks["solution"] = ("solution-architect", "architecture-reviewer", docs)
        if self._on("product-designer"):
            tracks["design"] = ("product-designer", "design-reviewer", f"{docs}\nYour design folder: {work / 'design'}")
        if not tracks:
            return docs

        async def approve(k: str) -> None:  # saved as each track is approved, so a stop keeps it
            done[k] = await self._track(item, *tracks[k])
            self._save(item, approved={n: str(p) for n, p in done.items()})

        if todo := [k for k in tracks if k not in done]:
            self._stage(item, "Solution")
            await asyncio.gather(*(approve(k) for k in todo))
        if self._on("security-reviewer"):
            self._stage(item, "Trust")
            tp1 = sorted(work.glob("security-reviewer-r*.md"))[-1:]
            for _ in range(self.cfg.max_rounds):
                n = self._next(item, "security-reviewer-gate")
                designs = "".join(f"\nApproved {k}: {v}" for k, v in done.items())
                gate = await self.step(item, "security-reviewer", f"Trust gate.\n{docs}{designs}\n" +
                                       (f"Your requirement check: {tp1[0]}" if tp1 else ""), "tech-lead", f"-gate{n}")
                v = verdict(gate)
                if v == "approve":
                    break
                if v not in done:
                    raise Waiting(f"Trust gate: {v or 'no verdict'}. Why: work/{item}/security-reviewer-gate{n}.md")
                done[v] = await self._track(item, *tracks[v], findings=gate)
                self._save(item, approved={k: str(v) for k, v in done.items()})
            else:
                raise Waiting(f"Trust gate not passed after {self.cfg.max_rounds} rounds. "
                              f"Last findings: work/{item}/security-reviewer-gate{n}.md")
        return docs + "".join(f"\nApproved {k}: {v}" for k, v in done.items()) + \
            (f"\nScreens: {work / 'design'}" if "design" in done else "")

    async def _track(self, item: str, maker: str, checker: str, prompt: str, findings: str = "") -> Path:
        """A maker and its checker, up to max_rounds. Returns the approved doc."""
        work = self.cfg.root / "work" / item
        for _ in range(self.cfg.max_rounds):
            r = f"-r{self._next(item, maker)}"  # numbered on from earlier runs, so every round is kept
            out = await self.step(item, maker, prompt + (f"\n\nRevise your last design for these findings:\n{findings}"
                                                         if findings else ""), checker, r)
            if "BLOCKED:" in out:
                raise Waiting(f"{maker}: " + out.split("BLOCKED:", 1)[1].strip().splitlines()[0])
            doc = work / f"{maker}{r}.md"
            if not self._on(checker) or "No screens:" in out:  # nothing drawn, nothing to review
                return doc
            rev = await self.step(item, checker, f"{prompt}\nTo review: {doc}", maker, r)
            v = verdict(rev)
            if v == "approve":
                return doc
            if v not in ("changes", "rework"):
                raise Waiting(f"{checker}: {v or 'no verdict'}. Why: work/{item}/{checker}{r}.md")
            findings = rev
        raise Waiting(f"{maker} and {checker} did not agree in {self.cfg.max_rounds} rounds. "
                      f"Last review: work/{item}/{checker}{r}.md")

    def _on(self, agent: str) -> bool:
        return self.cfg.agents[agent].on

    async def _build(self, item: str, title: str, repos: list[dict], req_docs: str, guidance: str = "",
                     plan: str | None = None, seed: str | Path | None = None) -> None:
        """Build a slice: one or more repos, each in its own worktree, tested together, merged together."""
        cfg, work = self.cfg, self.cfg.root / "work" / item
        one = len(repos) == 1
        st = _slice(self._load(item), work / "worktree")
        if not st.get("built"):  # first time; a resumed build keeps its worktrees, branches and rounds
            built = {}
            for repo in repos:
                path, wt = cfg.root / repo["path"], work / ("worktree" if one else f"worktree-{repo['name']}")
                base, branch = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip(), f"factory/{item}"
                start = []
                if cfg.finish["mode"] != "merge":  # it will be a pull request: start from the remote's latest base
                    remote = cfg.finish["remote"]
                    try:
                        git(path, "fetch", "-q", remote, base)
                    except subprocess.CalledProcessError as e:
                        raise Waiting(f"Fetching {base} from {remote} for {repo['name']} failed: "
                                      f"{e.stderr.strip()[:300]} Fix access, then answer to try again.")
                    start = [f"{remote}/{base}"]
                git(path, "worktree", "add", "-q", "-b", branch, str(wt), *start)
                # Read now, before any agent runs: an agent could rewrite wt/.git to point git somewhere else.
                # since: where the change starts. Your local base may be behind the remote's, and diffing against
                # it would show teammates' merged work as part of this change.
                built[repo["name"]] = {"base": base, "branch": branch, "worktree": str(wt),
                                       "since": git(path, "rev-parse", *(start or ["HEAD"])).strip(),
                                       "gitdir": (wt / ".git").read_text().split("gitdir:", 1)[1].strip()}
                if warm := config.warm_command(repo):  # only your code is here yet, so it may use the network
                    out = sandbox.run(shlex.split(warm), wt, sandbox.cache_dir(item), network=True, docker=cfg.docker)
                    (work / f"warm-{repo['name']}.log").write_text(out.stdout + out.stderr)
                    git(wt, "clean", "-fdxq")
                    if out.returncode != 0:
                        raise Waiting(f"Getting {repo['name']}'s packages failed: `{warm}` on {base}, before any change. "
                                      f"Output: work/{item}/warm-{repo['name']}.log. Fix it, or set "
                                      f"repos.{repo['name']}.warm to a command that only downloads, then answer.")
                if seed and (Path(seed) / repo["name"]).is_dir():  # a bug's failing test goes in first
                    if problem := _copy_tests(Path(seed) / repo["name"], wt):
                        raise Failed(problem)
                    b = built[repo["name"]]
                    self._commit(path, [f"--git-dir={b['gitdir']}", f"--work-tree={wt}"], f"{item}: failing test for {title}")
            self._save(item, phase="build", title=title, repos=repos, req_docs=req_docs, built=built,
                       plan=str(plan) if plan else None, seed=str(seed) if seed else None)
            st = self._load(item)
        built = st["built"]
        for r in repos:  # a worktree removed since (by hand, or by an older factory on a crash): rebuild it from its branch
            b, path = built[r["name"]], cfg.root / r["path"]
            if not Path(b["worktree"]).exists():
                git(path, "worktree", "prune")
                git(path, "worktree", "add", "-q", b["worktree"], b["branch"])
                b["gitdir"] = (Path(b["worktree"]) / ".git").read_text().split("gitdir:", 1)[1].strip()
                self._save(item, built=built)
        self.worktrees[item] = [(cfg.root / r["path"], Path(built[r["name"]]["worktree"])) for r in repos]
        docs = f"{req_docs}\nPlan: {plan or st.get('plan') or work / 'tech-lead.md'}"
        seed = seed or st.get("seed")
        cache = sandbox.cache_dir(item)
        findings = {r["name"]: guidance for r in repos}
        passed, last = set(), ""
        rounds = st.get("rounds_base") or 0
        cap = rounds + cfg.max_rounds
        while True:
            if rounds >= cap:
                raise Waiting(f"No agreement after {rounds} rounds. Last findings: {work.name}/{last}. "
                              "Options: give guidance, simplify the requirement, or stop.")
            rounds += 1
            status.update_item(item, rounds=rounds)
            for repo in repos:
                if repo["name"] in passed:
                    continue
                r = f"-r{rounds}" if one else f"-{repo['name']}-r{rounds}"
                if problem := await self._build_repo(item, title, repo, built[repo["name"]], docs, req_docs,
                                                     findings[repo["name"]], r, rounds, one, cache, seed):
                    findings[repo["name"]], last = problem
                else:
                    passed.add(repo["name"])
                    findings[repo["name"]] = ""
            if len(passed) < len(repos):
                continue
            wts = {r["name"]: Path(built[r["name"]]["worktree"]) for r in repos}
            for stage in (s for s in cfg.qa if s.get("apps")):
                self._stage(item, "QA")
                if problem := await self._app_qa(item, stage, wts, docs, f"-r{rounds}", cache):
                    last = f"qa-{stage['name']}-r{rounds}.md"
                    note = "" if one else "Fix the findings that are in your repo; if none are, change nothing.\n"
                    findings, passed = {r["name"]: note + problem for r in repos}, set()
                    break
            else:
                break
        self._save(item, phase="merge")
        await self._finish(item)

    async def _build_repo(self, item, title, repo, b, docs, req_docs, findings, r, rounds, one, cache, seed=None):
        """One round for one repo: build, QA, review, gate. None when it passes, else (findings, file)."""
        cfg, work = self.cfg, self.cfg.root / "work" / item
        path, test, wt = cfg.root / repo["path"], repo["test"], Path(b["worktree"])
        wgit = [f"--git-dir={b['gitdir']}", f"--work-tree={wt}"]
        part = "" if one else f"You build only the {repo['name']} repo's part of the plan.\n"
        self._stage(item, "Build")
        extra = repo.get("commands", [])  # the repo's own tools, such as a generator for a checked-in file
        await self.step(item, "builder", f"{part}{docs}\nTest command: {test}\n{ONLY_YOUR_TESTS}\n" +
                        (f"Other commands you may run: {', '.join(extra)}\n" if extra else "") +
                        (f"\nFix these findings, nothing else (leave anything under Follow-ups):\n{findings}"
                         if findings else "Build the plan."),
                        "qa", r, worktree=wt, stack=repo["stack"], bash_extra=[test, *extra])
        self._commit(path, wgit, f"{item}: {title} (round {rounds})", _agent_files(work, wt))
        # QA before review, so the reviewer also reads QA's tests: a test can rig the gate.
        self._stage(item, "QA")
        built = work / f"built{r}.patch"  # committed, so `git diff` in the worktree shows none of it
        built.write_text(git(path, *wgit, "diff", f"{b.get('since', b['base'])}...HEAD"))
        qa = await self.step(item, "qa", f"{part}{req_docs}\nStage: {cfg.qa_stages[0]}\nTest command: {test}\n"
                             f"{ONLY_YOUR_TESTS}\n"
                             f"The change is committed in your worktree, so `git diff` is empty. The change: {built}",
                             "code-reviewer", r, worktree=wt, bash_extra=[test])
        self._commit(path, wgit, f"{item}: QA tests (round {rounds})", _agent_files(work, wt))
        if verdict(qa) != "pass":
            return qa, f"qa{r}.md"
        if seed and (changed := _changed_tests(Path(seed) / repo["name"], wt)):
            return (f"The bug's failing test was changed or deleted: {', '.join(changed)}. Put it back exactly as it "
                    "was and fix the code instead.", "failing-test")
        diff = work / f"diff{r}.patch"
        diff.write_text(git(path, *wgit, "diff", f"{b.get('since', b['base'])}...HEAD"))
        self._save(item, diffs=self._load(item).get("diffs", {}) | {repo["name"]: str(diff)})
        review = await self.step(item, "code-reviewer", f"{part}{docs}\nDiff: {diff}", "pipeline", r, worktree=wt)
        if verdict(review) != "approve":
            return review, f"code-reviewer{r}.md"
        if brief := self._load(item).get("security_brief"):
            check = await self.step(item, "security-reviewer", f"Fix check.\n{part}Security brief: {brief}\n{docs}\n"
                                    f"Diff: {diff}", "pipeline", f"-fix{r}", worktree=wt)
            if verdict(check) != "approve":
                return check, f"security-reviewer-fix{r}.md"
        if "Follow-ups:" in review:  # design gaps and polish the reviewer chose not to block on
            later = review.split("Follow-ups:", 1)[1].strip()
            self._save(item, follow_ups=self._load(item).get("follow_ups", {}) | {repo["name"]: later})
        gate = sandbox.run(shlex.split(test), wt, cache, docker=self.cfg.docker)
        (work / f"gate{r}.log").write_text(gate.stdout + gate.stderr)
        if gate.returncode != 0:
            return f"Test command exit {gate.returncode}:\n{(gate.stdout + gate.stderr)[-3000:]}", f"gate{r}.log"
        return None

    async def _app_qa(self, item: str, stage: dict, wts: dict[str, Path], docs: str, r: str, cache: Path) -> str:
        """QA drives the running app in a browser. Returns findings, or "" on a pass."""
        cfg, work, name = self.cfg, self.cfg.root / "work" / item, stage["name"]
        # ponytail: apps use the ports in the config, so one app QA runs at a time; per-item ports when it queues.
        with open(cfg.root / "work" / ".app-qa.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            procs = []
            try:
                for rr in (x for x in cfg.repos if x["name"] in (stage.get("up") or [])):
                    cwd = wts.get(rr["name"]) or cfg.root / rr["path"]  # changed repos run from their worktrees
                    procs.append(sandbox.start(shlex.split(rr["run"]), cwd, cache, work / f"app-{rr['name']}{r}.log",
                                              docker=self.cfg.docker))
                if down := [u for u in stage["apps"].values() if not _answers(u)]:
                    return f"The app did not start: {', '.join(down)} did not answer in 30 s. Logs: {work}/app-*{r}.log"
                apps = "\n".join(f"- {k}: {u}" for k, u in stage["apps"].items())
                qa = await self.step(item, "qa", f"App QA.\n{docs}\nStage: {name}\nApps:\n{apps}\n"
                                     f"Save screenshots in: {work / 'app-qa'}", "pipeline", f"-{name}{r}",
                                     worktree=next(iter(wts.values())), browser=list(stage["apps"].values()))
            finally:
                for p in procs:
                    p.terminate()
                    try:
                        p.wait(5)
                    except subprocess.TimeoutExpired:
                        p.kill()
        if verdict(qa) == "unreachable":  # nothing in the app shows the change; tests and review cover it
            self._save(item, follow_ups=self._load(item).get("follow_ups", {}) |
                       {f"app QA ({name})": "the change can't be reached from the running app, so it was not checked there"})
            return ""
        return "" if verdict(qa) == "pass" else qa

    async def _finish(self, item: str) -> None:
        st = _slice(self._load(item), self.cfg.root / "work" / item / "worktree")
        mode = self.cfg.finish["mode"]
        later = "\n".join(f"{name}: {text}" for name, text in st.get("follow_ups", {}).items() if text)
        if mode != "merge" and (st.get("security") or st.get("security_brief")):
            mode = "local"  # pushing a fix tells anyone who can read the repo where the hole is
        if mode == "merge":
            for repo in st["repos"]:  # every checkout must be ready before any merges, so a slice lands whole
                b = st["built"][repo["name"]]
                _ready(self.cfg.root / repo["path"], b["base"], b["branch"])
            for repo in st["repos"]:
                b, path = st["built"][repo["name"]], self.cfg.root / repo["path"]
                self._merge(item, path, b["base"], b["branch"], st["title"])
            done, verb = "Merged. Done.", "Merged into"
        elif mode == "local":
            done, verb = ("Done. The fix is on local branch " + ", ".join(sorted({b["branch"] for b in st["built"].values()})) +
                          ", not pushed: it is a security fix, so release it the way your security process says."), "Left on a local branch in"
        else:
            urls = self._publish(item, st, mode == "pr", later)
            done = ("Draft pull requests: " + ", ".join(urls)) if urls else \
                "Pushed branch " + ", ".join(sorted({b["branch"] for b in st["built"].values()})) + "."
            verb = "Pushed from"
        for repo in st["repos"]:  # the branch stays; only the worktree goes
            git(self.cfg.root / repo["path"], "worktree", "remove", "--force", st["built"][repo["name"]]["worktree"])
        self.worktrees.pop(item, None)
        self._save(item, finished=done)
        status.handoff(item, "pipeline", "done", "merged" if mode == "merge" else mode, None)
        if later:
            self._say(item, f"**{done}** Follow-ups the reviewer did not block on:\n{later}")
        where = ", ".join(f"{r['name']} ({self.cfg.root / r['path']})" for r in st["repos"])
        await self._record(item, "-merge", f"{verb} {where}: {st['title']}\n"
                           f"Changes: {', '.join(st.get('diffs', {}).values())}\n"
                           f"{'Follow-ups: ' + later if later else ''}\n{st['req_docs']}")

    def _publish(self, item: str, st: dict, pr: bool, later: str) -> list[str]:
        """finish branch or pr: push each repo's branch, then open draft pull requests. Your checkout is not touched.
        A failure waits for you; answering runs it again, and what already happened is skipped."""
        remote, done = self.cfg.finish["remote"], dict(st.get("published", {}))
        for repo in st["repos"]:
            b, path = st["built"][repo["name"]], self.cfg.root / repo["path"]
            try:
                git(path, "push", "-q", remote, f"{b['branch']}:{b['branch']}")
            except subprocess.CalledProcessError as e:
                raise Waiting(f"Pushing {b['branch']} from {path} to {remote} failed: {e.stderr.strip()[:300]} "
                              "Fix access, then answer to try again.")
        if not pr:
            return []
        env = os.environ | ({"GH_TOKEN": _gh_token(acc)} if (acc := self.cfg.finish.get("account")) else {})
        parts = ", ".join(f"{r['name']} ({st['built'][r['name']]['branch']})" for r in st["repos"])
        for repo in st["repos"]:
            if repo["name"] in done:
                continue
            b, path = st["built"][repo["name"]], self.cfg.root / repo["path"]
            body = (f"Built by the factory, item `{item}`.\n\n" + (f"One change across {parts}: merge them together.\n\n"
                    if len(st["repos"]) > 1 else "") + (f"Follow-ups the reviewer did not block on:\n{later}\n" if later else ""))
            out = subprocess.run(["gh", "pr", "create", "--draft", "--base", b["base"], "--head", b["branch"],
                                  "--title", st["title"], "--body", body], cwd=path, env=env,
                                 capture_output=True, text=True)
            if out.returncode != 0:
                raise Waiting(f"Opening the pull request for {repo['name']} failed: {out.stderr.strip()[:300]} "
                              "Fix access, then answer to try again.")
            done[repo["name"]] = out.stdout.strip().splitlines()[-1]
            self._save(item, published=done)
        return [done[r["name"]] for r in st["repos"]]

    async def _record(self, item: str, suffix: str, what: str) -> None:
        """App Knowledge's Record job. Best effort: the work it records stands even if this fails."""
        try:
            await self.step(item, "app-knowledge", f"Job: Record\n{what}", "done", suffix, worktree=self.cfg.root)
        except Exception as e:
            print(f"warn App Knowledge did not record {item}{suffix}: {e}")

    @staticmethod
    def _merge(item: str, path: Path, base: str, branch: str, title: str) -> None:
        """Merge into your checkout only if it is still on the base branch with no uncommitted changes."""
        lock = Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()) / "factory-merge.lock"
        with lock.open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)  # one merge per repo at a time
            _ready(path, base, branch)
            try:
                git(path, "merge", "--no-ff", "-q", branch, "-m", f"Merge {item}: {title}")
            except subprocess.CalledProcessError as e:
                subprocess.run([*SAFE_GIT, "-C", str(path), "merge", "--abort"], capture_output=True)
                raise Failed(f"merge of {branch} into {base} conflicted; your checkout is unchanged. {e.stderr.strip()}")

    @staticmethod
    def _commit(path: Path, wgit: list[str], message: str, new: set[str] | None = None) -> None:
        """Commit everything (new=None), or changes to tracked files plus only the new files in `new`:
        what agents wrote themselves. Output of running the tests (target/, caches, reports) stays out."""
        if new is None:
            git(path, *wgit, "add", "-A")
        else:
            wt = Path(next(a.split("=", 1)[1] for a in wgit if a.startswith("--work-tree=")))  # paths are relative to it
            git(wt, *wgit, "add", "-u")
            untracked = git(wt, *wgit, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
            if keep := [f for f in untracked if f and f in new]:
                git(wt, *wgit, "add", "--", *keep)
        if git(path, *wgit, "diff", "--cached", "--name-only"):  # untracked leftovers alone are no change
            git(path, *wgit, "commit", "-q", "-m", message)


def _answers(url: str, wait: float = 30) -> bool:
    """True once the URL answers at all (any HTTP status), within wait seconds."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except urllib.error.HTTPError:
            return True
        except OSError:
            time.sleep(0.5)
    return False


# A suite can take many minutes, and the gate runs all of it after review anyway.
ONLY_YOUR_TESTS = ("The gate runs the whole test command after review, so do not run all of it yourself. Run only the "
                   "tests your change touches, by adding arguments to the test command (one test file, class or "
                   "module), as often as you need.")

def _slice(st: dict, worktree: Path) -> dict:
    """State saved before slices had one repo at the top level; read it as a slice of one."""
    if "built" not in st and st.get("gitdir"):
        st = st | {"repos": [st["repo"]], "diffs": {st["repo"]["name"]: st.get("diff", "")},
                   "built": {st["repo"]["name"]: {"base": st["base"], "branch": st["branch"], "gitdir": st["gitdir"],
                                                  "worktree": str(worktree)}}}
    return st


def _agent_files(work: Path, wt: Path) -> set[str]:
    """Files under the worktree that agents created or edited with their own tools, from the audit log,
    as paths relative to the worktree."""
    out, root = set(), os.path.realpath(wt)
    audit = work / "audit.jsonl"
    for line in audit.read_text().splitlines() if audit.exists() else []:
        e = json.loads(line)
        if e.get("tool") not in ("Write", "Edit", "MultiEdit", "NotebookEdit") or e.get("denied"):
            continue
        if m := re.search(r'"(?:file_path|notebook_path)": ("(?:[^"\\]|\\.)*")', e.get("input", "")):
            p = os.path.realpath(json.loads(m.group(1)))
            if p.startswith(root + os.sep):
                out.add(os.path.relpath(p, root))
    return out


def _gh_token(account: str) -> str:
    """finish.account: open pull requests as this gh login, whichever one is active."""
    out = subprocess.run(["gh", "auth", "token", "--user", account], capture_output=True, text=True)
    if out.returncode != 0:
        raise Waiting(f"gh has no login for {account}: run gh auth login, then answer to try again.")
    return out.stdout.strip()


def _ready(path: Path, base: str, branch: str) -> None:
    """Your checkout must still be on the base branch with no uncommitted changes."""
    now = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if now != base or git(path, "status", "--porcelain", "--untracked-files=no"):
        raise Waiting(f"Ready to merge {branch}, but {path} is on {now} or has uncommitted changes. "
                      f"Switch it to {base} with a clean tree, then answer to merge.")


def owner() -> str:
    """Who runs this factory: the git email, else the login name."""
    try:
        return subprocess.run(["git", "config", "user.email"], capture_output=True, text=True).stdout.strip() or \
            getpass.getuser()
    except OSError:
        return getpass.getuser()


def git_name() -> str | None:
    try:
        return subprocess.run(["git", "config", "user.name"], capture_output=True, text=True).stdout.strip() or None
    except OSError:
        return None


def summary(text: str) -> str:
    """The first few plain lines of an agent's output, for the team view."""
    lines = [ln.strip(" #*-|") for ln in (text or "").splitlines() if ln.strip() and not ln.startswith("VERDICT:")]
    return " ".join(lines)[:300]


def _copy_tests(src: Path, dst: Path) -> str | None:
    """Copy an agent's test files into a worktree. Plain files only: a link could point anywhere."""
    for f in sorted(src.rglob("*")):
        if f.is_symlink():
            return f"{f.relative_to(src)} is a link; write the test as a plain file."
        if f.is_file():
            to = dst / f.relative_to(src)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, to)
    return None


def _changed_tests(src: Path, wt: Path) -> list[str]:
    """The failing test's files that are no longer exactly as the investigator wrote them."""
    if not src.is_dir():
        return []
    out = []
    for f in sorted(src.rglob("*")):
        if f.is_file() and not f.is_symlink():
            rel = f.relative_to(src)
            if not (wt / rel).is_file() or (wt / rel).read_bytes() != f.read_bytes():
                out.append(str(rel))
    return out
