"""Load and check a project's factory.yaml, and work out the path each work type takes."""
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

AGENTS = {
    "product-strategist", "requirement-analyst", "market-research", "app-knowledge",
    "vision-reviewer", "factory-coach", "solution-architect", "architecture-reviewer",
    "product-designer", "design-reviewer", "security-reviewer", "tech-lead", "builder",
    "code-reviewer", "qa", "intake", "bug-investigator", "release-manager", "release-watcher",
}
CORE = {"intake", "app-knowledge", "tech-lead", "builder"}
# A checker makes no sense when its maker is off.
PAIRS = {"design-reviewer": "product-designer", "architecture-reviewer": "solution-architect"}
# ponytail: offline list of model ids; ask the Models API once the runner has credentials.
KNOWN_MODELS = {
    "claude-fable-5-2", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5",
    "claude-sonnet-5", "claude-haiku-5-5",
}
DEFAULT_MODELS = {
    "default": "claude-sonnet-5-5",
    "agents": {a: "claude-opus-5-5" for a in (
        "product-strategist", "requirement-analyst", "vision-reviewer", "solution-architect",
        "architecture-reviewer", "security-reviewer", "code-reviewer", "factory-coach", "bug-investigator")}
    | {"app-knowledge": "claude-haiku-5-5", "intake": "claude-haiku-5-5"},
}
# Stage -> the agent that makes it (dropping the maker drops the stage) and its checkers.
# strict: each agent runs only the commands its file lists. open: any command, still in the OS sandbox.
# full: any command with no network or write limits; the OS still refuses secret files.
ACCESS = ("strict", "open", "full")
# Hosts a stack's own test command needs (package downloads). Projects add more under sandbox.allowed_domains.
JVM = ["repo.maven.apache.org", "repo1.maven.org", "services.gradle.org", "plugins.gradle.org"]
STACK_DOMAINS = {"python": ["pypi.org", "files.pythonhosted.org"], "web": ["registry.npmjs.org"],
                 "android": ["services.gradle.org", "dl.google.com", "repo.maven.apache.org"],
                 "infrastructure": ["registry.terraform.io", "releases.hashicorp.com"],
                 "java": JVM, "kotlin": JVM, "go": ["proxy.golang.org", "sum.golang.org"],
                 "rust": ["index.crates.io", "static.crates.io"], "ruby": ["rubygems.org"],
                 "dotnet": ["api.nuget.org"]}
FINISH = ("merge", "branch", "pr")
# Maven and Gradle ignore the proxy the agents' sandbox uses to allow package hosts, so these stacks' packages
# are fetched once by the pipeline before any agent runs.
WARM_STACKS = {"java", "kotlin", "android"}


def warm_command(repo: dict) -> str | None:
    """The command that fills the item's package cache before the builder starts, or None."""
    if "warm" in repo:
        return repo["warm"] or None  # warm: "" turns it off
    return repo["test"] if repo.get("stack") in WARM_STACKS else None
from pipeline import FACTORY_DIR

STACKS_DIR = FACTORY_DIR / "stacks"

STAGES = {
    "Intake": ("intake", []),
    "Requirement": ("requirement-analyst", ["vision-reviewer"]),
    "Solution": ("solution-architect", ["architecture-reviewer"]),
    "Design": ("product-designer", ["design-reviewer"]),
    "Trust": ("security-reviewer", []),
    "Plan": ("tech-lead", []),
    "Diagnose": ("bug-investigator", []),
    "Build": ("builder", ["code-reviewer"]),
    "QA": ("qa", []),
    "Release": ("release-manager", ["release-watcher"]),
}
PATHS = {
    "Feature": ["Intake", "Requirement", ("Solution", "Design"), "Trust", "Plan", "Build", "QA", "Release"],
    "Bug": ["Intake", "Diagnose", "Build", "QA", "Release"],
    "Security": ["Intake", "Trust", "Diagnose", "Build", "QA", "Release"],
    "Tech debt": ["Intake", "Plan", "Build", "QA", "Release"],
}


class ConfigError(Exception):
    pass


@dataclass
class Agent:
    on: bool = True
    instead: str = "skip"  # "you" or "skip" when off
    risk_accepted: bool = False
    max_turns: int | None = None  # None: the agent file's own limit


@dataclass
class Config:
    project: str
    repos: list[dict]
    agents: dict[str, Agent]
    models: dict
    qa_stages: list[str]
    max_rounds: int
    wip_limit: int
    root: Path
    per_run_budget: dict = field(default_factory=dict)
    knowledge_url: str = ""
    front_door: dict = field(default_factory=dict)
    skill_changes: dict = field(default_factory=dict)   # agent -> {"add": [...], "remove": [...]}
    skills_dir: Path | None = None                      # the project's own skills plugin
    allowed_domains: list = field(default_factory=list) # the only hosts agents' commands may reach
    warnings: list[str] = field(default_factory=list)
    qa: list[dict] = field(default_factory=list)       # each QA stage: name, up (repos to run), apps (name -> URL)
    browser_mcp: str = "@playwright/mcp@0.0.86"        # the browser tools app QA drives, an exact npm version
    knowledge_store: str = "files"                     # files, postgres or gbrain (see pipeline/knowledge.py)
    knowledge_path: Path | None = None                 # files: the folder of pages
    status_url: str | None = None                      # team.database: one status database the team shares
    stacks_dir: Path | None = None                     # the project's own builder guides, <dir>/<stack>/builder.md
    docker: bool = False                               # sandbox.docker: the gate and agents may use Docker
    access: str = "strict"                             # sandbox.access: strict, open or full
    finish: dict = field(default_factory=lambda: {"mode": "merge", "remote": "origin"})
    notify: dict = field(default_factory=lambda: {"desktop": True})  # desktop, slack_webhook_env

    @property
    def knowledge_home(self) -> Path:
        """GBRAIN_HOME for this project's App Knowledge brain (kept out of git)."""
        return self.root / ".factory"

    def budget_for(self, agent: str) -> float | None:
        """None on a Claude plan: the dollars are only what the API would charge, so there is nothing to cap."""
        if not pays_per_token():
            return None
        return float(self.per_run_budget.get(agent, self.per_run_budget["default"]))

    def model_for(self, agent: str, stack: str | None = None) -> str:
        if stack and stack in self.models.get("builders", {}):
            return self.models["builders"][stack]
        return self.models["agents"].get(agent, self.models["default"])


def _agent(name: str, raw) -> Agent:
    if isinstance(raw, bool):  # YAML reads on/off as booleans
        return Agent(on=raw)
    if isinstance(raw, dict):
        on = raw.get("on", raw.get(True, True))  # `on:` as a key also loads as True
        turns = raw.get("max_turns")
        if turns is not None and not (isinstance(turns, int) and turns > 0):
            raise ConfigError(f"agents.{name}.max_turns: expected a positive number, got {turns!r}")
        return Agent(on=bool(on), instead=raw.get("instead", "skip"),
                     risk_accepted=bool(raw.get("risk_accepted", False)), max_turns=turns)
    raise ConfigError(f"agents.{name}: expected on, off or a mapping, got {raw!r}")


def pays_per_token() -> bool:
    """True when agents bill per token (an API key, Bedrock or Vertex); false on a Claude plan sign-in."""
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_USE_BEDROCK")
                or os.environ.get("CLAUDE_CODE_USE_VERTEX"))


def load_env(path: Path) -> None:
    """Each person's own settings (database URL, gh login) from a .env next to factory.yaml.
    A variable already set in the shell wins."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip().removeprefix("export ").strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = (s.strip() for s in line.split("=", 1))
            if len(v) > 1 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            os.environ.setdefault(k, v)


def load(path: str | Path) -> Config:
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"no config at {path}")
    load_env(path.parent / ".env")
    raw = yaml.safe_load(path.read_text()) or {}
    errors, warnings = [], []

    project = raw.get("project") or errors.append("project: missing") or ""
    repos = raw.get("repos") or []
    if not repos:
        errors.append("repos: at least one repo is needed")
    for i, r in enumerate(repos):
        cmds = r.get("commands", [])
        if not (isinstance(cmds, list) and all(isinstance(c, str) and c.strip() for c in cmds)):
            errors.append(f"repos[{i}].commands: expected a list of commands, got {cmds!r}")
        for key in ("name", "path", "stack", "test"):
            if not r.get(key):
                errors.append(f"repos[{i}].{key}: missing")
        p = r.get("path", "")
        if p and "://" not in p and not (path.parent / p).exists():
            warnings.append(f"repo {r.get('name')}: path {p} not found")

    agents_raw = dict(raw.get("agents") or {})
    max_rounds = int((agents_raw.pop("loops", None) or {}).get("max_rounds", 3))
    agents = {a: Agent() for a in AGENTS}
    for name, val in agents_raw.items():
        if name not in AGENTS:
            errors.append(f"agents.{name}: unknown agent")
            continue
        agents[name] = _agent(name, val)
    for name, a in agents.items():
        if a.on:
            continue
        if name in CORE:
            errors.append(f"agents.{name}: core agent, cannot be turned off")
        if name == "security-reviewer" and not a.risk_accepted:
            errors.append("agents.security-reviewer: off needs risk_accepted: true")
        if a.instead not in ("you", "skip"):
            errors.append(f"agents.{name}.instead: must be you or skip")
    for checker, maker in PAIRS.items():
        if agents[checker].on and not agents[maker].on:
            errors.append(f"agents.{checker}: on while {maker} is off")

    m = raw.get("models") or {}
    models = {"default": m.get("default", DEFAULT_MODELS["default"]),
              "agents": DEFAULT_MODELS["agents"] | (m.get("agents") or {}),
              "builders": m.get("builders") or {}}
    for name in set(models["agents"]) - AGENTS:
        errors.append(f"models.agents.{name}: unknown agent")
    for mid in {models["default"], *models["agents"].values(), *models["builders"].values()}:
        if mid not in KNOWN_MODELS:
            errors.append(f"models: unknown model {mid}")

    stages = ((raw.get("qa") or {}).get("stages")) or [{"name": "local"}]
    qa_stages = [s["name"] if isinstance(s, dict) else str(s) for s in stages]
    qa = [s if isinstance(s, dict) else {"name": str(s)} for s in stages]
    names = {r.get("name"): r for r in repos}
    for s in qa:
        for u in s.get("up") or []:
            if u not in names or not names[u].get("run"):
                errors.append(f"qa.stages.{s['name']}.up: {u} is not a repo with a run command")
        for app, url in (s.get("apps") or {}).items():
            if not str(url).startswith(("http://", "https://")):
                errors.append(f"qa.stages.{s['name']}.apps.{app}: needs an http(s) URL")

    per_run = {"default": 3, "builder": 5} | (((raw.get("budgets") or {}).get("per_run")) or {})

    slug = "".join(ch if ch.isalnum() else "_" for ch in str(project).lower())
    kn = raw.get("knowledge") or {}
    knowledge_store = kn.get("store", "files")
    if knowledge_store not in ("files", "postgres", "gbrain"):
        errors.append(f"knowledge.store: {knowledge_store} is not one of files, postgres, gbrain")
    if knowledge_store == "postgres" and not kn.get("url"):
        errors.append("knowledge.url: the Postgres database for the store, like postgresql://host/db")
    knowledge_url = kn.get("url") or (f"postgresql://localhost:5433/ak_{slug}" if knowledge_store == "gbrain" else "")
    knowledge_path = path.parent.resolve() / kn.get("path", "knowledge")

    if agents["vision-reviewer"].on and not (path.parent / "company" / "vision.md").exists():
        warnings.append("vision-reviewer is on but company/vision.md is missing: it has nothing to judge against")
    sk = raw.get("skills") or {}
    skills_dir = path.parent.resolve() / sk.get("dir", "factory-skills")
    skill_changes = {}
    for name, change in (sk.get("agents") or {}).items():
        if name not in AGENTS:
            errors.append(f"skills.agents.{name}: unknown agent")
        elif not isinstance(change, dict) or set(change) - {"add", "remove"}:
            errors.append(f"skills.agents.{name}: use add: [...] and remove: [...]")
        else:
            skill_changes[name] = {"add": list(change.get("add") or []), "remove": list(change.get("remove") or [])}

    domains = [d for r in repos for d in STACK_DOMAINS.get(r.get("stack"), [])]
    sb = raw.get("sandbox") or {}
    domains += [d for d in sb.get("allowed_domains", []) if d not in domains]
    docker = bool(sb.get("docker", False))
    access = sb.get("access", "strict")
    if access not in ACCESS:
        errors.append(f"sandbox.access: {access!r} is not one of {', '.join(ACCESS)}")
    elif access == "full":
        warnings.append("sandbox.access is full: agents' commands may write anywhere you can and reach any host, so "
                        "text written to trick an agent (in a request, an issue, a web page or a dependency) can "
                        "change or send anything except secret files, which the OS still refuses. Secret variables "
                        "and pushes stay blocked.")
    elif access == "open":
        warnings.append("sandbox.access is open: agents may run any command, so text written to trick an agent "
                        "(in a request, an issue, a web page or a dependency) can run commands as you. Secret files, "
                        "secret variables and pushes stay blocked.")
    if docker:
        warnings.append("sandbox.docker is on: code the agents write can use Docker, and through it this whole "
                        "machine. Use it only where that is acceptable.")
    stacks_dir = path.parent.resolve() / raw.get("stacks", "factory-stacks")
    for r in repos:
        s = r.get("stack")
        if s and not ((stacks_dir / str(s) / "builder.md").exists() or (STACKS_DIR / str(s) / "builder.md").exists()):
            warnings.append(f"repo {r.get('name')}: no builder guide for stack {s!r}, so the general builder is used. "
                            f"Add {stacks_dir.name}/{s}/builder.md to teach it your stack." +
                            ("" if s in STACK_DOMAINS else " Package hosts it needs go under sandbox.allowed_domains."))
    fin = raw.get("finish") or {}
    finish = {"mode": fin.get("mode", "merge"), "remote": fin.get("remote", "origin"),
              # a shared config can't name one person's login, so each person may set their own
              "account": os.environ.get("FACTORY_GH_ACCOUNT") or fin.get("account")
                         or (raw.get("front_door") or {}).get("account")}
    if finish["mode"] not in FINISH:
        errors.append(f"finish.mode: {finish['mode']} is not one of {', '.join(FINISH)}")

    front_door = raw.get("front_door") or {}
    if front_door.get("board") == "github":
        if "/" not in str(front_door.get("repo", "")):
            errors.append("front_door.repo: owner/name of the repo that holds the issues")
        if not isinstance(front_door.get("project"), int):
            errors.append("front_door.project: the GitHub project number")
    elif front_door.get("board"):
        errors.append(f"front_door.board: {front_door['board']} is not supported yet; use github")

    if errors:
        raise ConfigError("\n".join(errors))
    return Config(project, repos, agents, models, qa_stages, max_rounds,
                  int(raw.get("wip_limit", 3)), path.parent.resolve(), per_run, knowledge_url, front_door,
                  skill_changes, skills_dir, domains, warnings, qa,
                  (raw.get("qa") or {}).get("browser", "@playwright/mcp@0.0.86"), knowledge_store, knowledge_path,
                  (raw.get("team") or {}).get("database"), stacks_dir, docker, access, finish,
                  {"desktop": True} | (raw.get("notify") or {}))


def paths(cfg: Config) -> dict[str, list[str]]:
    """Each work type's stages after agents turned off are dropped or sent to you."""
    def label(stage: str) -> str | None:
        maker, _ = STAGES[stage]
        a = cfg.agents[maker]
        if not a.on:
            return f"{stage}(you)" if a.instead == "you" else None
        return f"QA({cfg.qa_stages[0]})" if stage == "QA" else stage

    out = {}
    for kind, steps in PATHS.items():
        row = []
        for s in steps:
            if isinstance(s, tuple):
                par = [x for x in map(label, s) if x]
                if par:
                    row.append(" | ".join(par))
            elif (x := label(s)):
                row.append(x)
        out[kind] = row
    return out


def notes(cfg: Config) -> list[str]:
    out = []
    for name in sorted(cfg.agents):
        a = cfg.agents[name]
        if not a.on:
            out.append(f"{name} is off: " + ("you do this step" if a.instead == "you" else "skipped, handoffs marked not checked"))
    return out
