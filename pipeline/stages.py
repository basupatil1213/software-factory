"""Moves one work item through the smallest loop:
Intake > Requirement > Plan > Build <> Review > QA (local) > merge.
Agents only think; the pipeline owns git, the test gate, merges and the status table."""
import asyncio
import fcntl
import hashlib
import json
import os
import re
import shlex
import subprocess
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from pipeline import board as gh_board
from pipeline import runner, sandbox, status
from pipeline.config import Config

BUILDABLE = {"feature", "change"}  # other paths arrive in step 4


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
        self.counters = {}  # item -> {name: last round number used in this run}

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
        path = self.cfg.root / "work" / item / f"{agent}{suffix}.md"
        # Progress: a step that already finished with this same prompt is not run again; its saved output is used.
        done = hashlib.sha256(f"{agent}\n{prompt}".encode()).hexdigest()[:16]
        if path.exists() and self._load(item).get("steps", {}).get(path.stem) == done:
            return path.read_text()
        res = await self.run(self.cfg, item, agent, prompt, **kw)
        text = res.get("text") or ""
        path.write_text(text)
        verdict_, rel = verdict(text) or field(text, "TYPE"), str(path.relative_to(self.cfg.root))
        hid = status.handoff(item, agent, to, verdict_, rel)
        if comment := self._say(item, gh_board.handoff_comment(agent, to, verdict_, rel, text)):
            status.set_comment(hid, comment)
        if res["status"] == "timeout":
            raise Interrupted(f"{agent}: {res.get('error')}")
        if res["status"] != "ok":
            raise Failed(f"{agent} stopped: {res['status']} {res.get('error') or ''}".strip())
        self._save(item, steps=self._load(item).get("steps", {}) | {path.stem: done})
        return text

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
            return self._build(item, st["title"], st["repo"], st["req_docs"], guidance=note)
        if kind == "solution":  # approved tracks are kept; the rest runs again with the answer
            return self._design_plan_build(item, st["title"], f"{st['docs']}\n\n{note}".strip())
        return self._feature(item, f"{st.get('request') or status.item(item)['title']}\n\n{note}".strip())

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
        self._save(item, request=request)
        self._begin(item, "feature", "")
        await self._run(item, self._feature(item, request))
        return item

    async def resume(self, item: str, answer: str = "") -> None:
        """Carry on a waiting item with your answer, or an interrupted one, from where it stopped."""
        row = status.item(item)
        if row["state"] not in ("waiting", "interrupted") or (row["state"] == "waiting" and not answer):
            raise ValueError(f"{item} is {row['state']}: only a waiting item (with an answer) or an interrupted one resumes")
        if row.get("issue"):
            self.issues[item] = row["issue"]
        st = self._load(item)
        if row["state"] == "interrupted" and not answer and st.get("entry"):
            kind, note = st["entry"]["kind"], st["entry"]["note"]  # replay the same run; finished steps are reused
        else:
            kind = st.get("phase") if st.get("phase") in ("merge", "build", "solution") else "feature"
            note = f"Owner's answer to \"{row['question']}\": {answer}" if answer else ""
            self._begin(item, kind, note)
        work = self._entry(item, kind, note)
        status.update_item(item, state="running", question=None)
        self._say(item, f"Resumed with your answer: {answer}" if answer else "Resumed after an interruption.")
        await self._run(item, work)

    def _save(self, item: str, **fields) -> None:
        """Where the item is, so it can resume: work/<item>/state.json."""
        p = self.cfg.root / "work" / item / "state.json"
        p.write_text(json.dumps(self._load(item) | fields, indent=1))

    def _load(self, item: str) -> dict:
        p = self.cfg.root / "work" / item / "state.json"
        return json.loads(p.read_text()) if p.exists() else {}

    async def _run(self, item: str, work) -> None:
        status.update_item(item, pid=os.getpid())
        try:
            await work
            self._stage(item, "Done", state="done")
            self._say(item, "Merged. Done.")
        except Waiting as w:
            self._stage(item, "Waiting on you", state="waiting", question=str(w))
            self._say(item, f"**Waiting on you.** {w}")
        except Interrupted as e:  # keep the worktree and the saved place; resume carries on
            status.update_item(item, state="interrupted", question=f"{status.INTERRUPTED} ({e})"[:500])
            self._say(item, f"**Interrupted.** {e}. It carries on with resume or the next sync.")
        except Exception as e:  # Failed, or anything unexpected: the item must not stay "running"
            reason = str(e) if isinstance(e, Failed) else f"{type(e).__name__}: {e}"
            status.update_item(item, stage="Failed", state="failed", question=reason[:500])
            self._stage(item, "Failed")
            self._say(item, f"**Failed.** {reason}")
            if item in self.worktrees:  # keep the branch for a look; drop the checkout
                repo, wt = self.worktrees.pop(item)
                subprocess.run([*SAFE_GIT, "-C", str(repo), "worktree", "remove", "--force", str(wt)], capture_output=True)

    async def _feature(self, item: str, request: str) -> None:
        repos = "\n".join(f"- {r['name']} ({r['stack']})" for r in self.cfg.repos)
        card = await self.step(item, "intake", f"Request:\n{request}\n\nThis project's Company Knowledge: "
                               f"{self.cfg.root / 'company'}\nIts repos (the knowledge store may not know them all "
                               f"yet):\n{repos}", "requirement-analyst")
        kind, title = (field(card, "TYPE") or "").lower(), field(card, "TITLE") or request[:60]
        status.update_item(item, type=kind or "unknown", title=title)
        for name in ("MISSING", "DUPLICATE"):
            if (v := field(card, name)) and v.lower() != "none":
                raise Waiting(f"Intake: {name.lower()}: {v}")
        if kind not in BUILDABLE:
            raise Waiting(f"Intake sorted this as {kind or 'unclear'}; only feature and change run in this version.")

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
        if (questions := field(card, "RESEARCH")) and questions.lower() != "none" and self._on("market-research"):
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

    async def _plan_and_build(self, item: str, title: str, docs: str) -> None:
        self._stage(item, "Plan")
        repos = "\n".join(f"- {r['name']} ({r['stack']}) at {self.cfg.root / r['path']}" for r in self.cfg.repos)
        plan = await self.step(item, "tech-lead", f"{docs}\n\nRepos:\n{repos}", "builder")
        name = field(plan, "REPO") if len(self.cfg.repos) > 1 else self.cfg.repos[0]["name"]
        repo = next((r for r in self.cfg.repos if r["name"] == name), None)
        if not repo:
            raise Waiting(f"Plan names repo {name!r}, which is not in the config.")
        await self._build(item, title, repo, docs)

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

    async def _build(self, item: str, title: str, repo: dict, req_docs: str, guidance: str = "") -> None:
        cfg, work = self.cfg, self.cfg.root / "work" / item
        path, test = cfg.root / repo["path"], repo["test"]
        wt, st = work / "worktree", self._load(item)
        if not st.get("gitdir"):  # first time; a resumed build keeps its worktree, branch and rounds
            base, branch = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip(), f"factory/{item}"
            git(path, "worktree", "add", "-q", "-b", branch, str(wt))
            # Read now, before any agent runs: an agent could rewrite wt/.git to point git somewhere else.
            gitdir = (wt / ".git").read_text().split("gitdir:", 1)[1].strip()
            self._save(item, phase="build", title=title, repo=repo, req_docs=req_docs,
                       base=base, branch=branch, gitdir=gitdir)
            st = self._load(item)
        self.worktrees[item] = (path, wt)
        base, wgit = st["base"], [f"--git-dir={st['gitdir']}", f"--work-tree={wt}"]
        docs = f"{req_docs}\nPlan: {work / 'tech-lead.md'}"
        cache = sandbox.cache_dir(item)
        findings, last = guidance, ""
        rounds = st.get("rounds_base") or 0
        cap = rounds + cfg.max_rounds
        while True:
            if rounds >= cap:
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
            if gate.returncode != 0:
                last = f"gate{r}.log"
                findings = f"Test command exit {gate.returncode}:\n{(gate.stdout + gate.stderr)[-3000:]}"
                continue
            for stage in (s for s in cfg.qa if s.get("apps")):
                self._stage(item, "QA")
                if findings := await self._app_qa(item, stage, repo, wt, docs, r, cache):
                    last = f"qa-{stage['name']}{r}.md"
                    break
            else:
                break
        self._save(item, phase="merge", diff=str(work / f"diff{r}.patch"))
        await self._finish(item)

    async def _app_qa(self, item: str, stage: dict, repo: dict, wt: Path, docs: str, r: str, cache: Path) -> str:
        """QA drives the running app in a browser. Returns findings, or "" on a pass."""
        cfg, work, name = self.cfg, self.cfg.root / "work" / item, stage["name"]
        # ponytail: apps use the ports in the config, so one app QA runs at a time; per-item ports when it queues.
        with open(cfg.root / "work" / ".app-qa.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            procs = []
            try:
                for rr in (x for x in cfg.repos if x["name"] in (stage.get("up") or [])):
                    cwd = wt if rr["name"] == repo["name"] else cfg.root / rr["path"]  # the change runs from its worktree
                    procs.append(sandbox.start(shlex.split(rr["run"]), cwd, cache, work / f"app-{rr['name']}{r}.log"))
                if down := [u for u in stage["apps"].values() if not _answers(u)]:
                    return f"The app did not start: {', '.join(down)} did not answer in 30 s. Logs: {work}/app-*{r}.log"
                apps = "\n".join(f"- {k}: {u}" for k, u in stage["apps"].items())
                qa = await self.step(item, "qa", f"App QA.\n{docs}\nStage: {name}\nApps:\n{apps}\n"
                                     f"Save screenshots in: {work / 'app-qa'}", "pipeline", f"-{name}{r}",
                                     worktree=wt, browser=list(stage["apps"].values()))
            finally:
                for p in procs:
                    p.terminate()
                    try:
                        p.wait(5)
                    except subprocess.TimeoutExpired:
                        p.kill()
        return "" if verdict(qa) == "pass" else qa

    async def _finish(self, item: str) -> None:
        st, work = self._load(item), self.cfg.root / "work" / item
        path, wt = self.cfg.root / st["repo"]["path"], work / "worktree"
        self._merge(item, path, st["base"], st["branch"], st["title"])
        git(path, "worktree", "remove", "--force", str(wt))
        self.worktrees.pop(item, None)
        status.handoff(item, "pipeline", "done", "merged", None)
        await self._record(item, "-merge", f"Merged into {st['repo']['name']} ({path}): {st['title']}\n"
                           f"Change: {st['diff']}\n{st['req_docs']}")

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
            now = git(path, "rev-parse", "--abbrev-ref", "HEAD").strip()
            if now != base or git(path, "status", "--porcelain", "--untracked-files=no"):
                raise Waiting(f"Ready to merge {branch}, but {path} is on {now} or has uncommitted changes. "
                              f"Switch it to {base} with a clean tree, then answer to merge.")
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
