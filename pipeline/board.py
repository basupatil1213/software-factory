"""The GitHub front door: one issue and project card per item, a comment per handoff.
The board is a view of the status table; the pipeline is the only writer."""
import json
import subprocess

STAGE_FIELD = "Stage"
COLUMNS = ["Intake", "Diagnose", "Requirement", "Solution", "Trust", "Plan", "Build", "QA", "Waiting on you", "Done", "Failed"]
LABEL = "factory"
RATINGS = {"+1": 1, "-1": -1}
ANSWER = "/answer"  # a comment starting with this resumes a waiting item


ENV: dict | None = None  # front_door.account: the gh login for board calls, set by GitHubBoard


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True, env=ENV).stdout


def account_env(account: str | None) -> dict | None:
    """gh calls as this login, whichever one is active; None keeps the active login."""
    if not account:
        return None
    import os
    out = subprocess.run(["gh", "auth", "token", "--user", account], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"gh has no login for {account}: run gh auth login")
    return os.environ | {"GH_TOKEN": out.stdout.strip()}


class GitHubBoard:
    def __init__(self, repo: str, project: int, account: str | None = None):
        global ENV
        self.repo, self.project, self.owner = repo, str(project), repo.split("/")[0]
        ENV = account_env(account)

    def setup(self) -> None:
        """Create the label and the Stage field once. Grouping the board by Stage is a view
        setting GitHub does not expose to the API: set it once in the project's UI."""
        subprocess.run(["gh", "label", "create", LABEL, "--repo", self.repo, "--color", "5319e7",
                        "--description", "Work for the software factory"], capture_output=True, env=ENV)
        fields = json.loads(gh("project", "field-list", self.project, "--owner", self.owner, "--format", "json"))
        stage = next((f for f in fields["fields"] if f["name"] == STAGE_FIELD), None)
        if not stage:
            gh("project", "field-create", self.project, "--owner", self.owner, "--name", STAGE_FIELD,
               "--data-type", "SINGLE_SELECT", "--single-select-options", ",".join(COLUMNS))
        elif missing := [c for c in COLUMNS if c not in {o["name"] for o in stage.get("options", [])}]:
            # ponytail: the API replaces every option (and clears cards' values), so adding is left to you.
            print(f"Add these options to the board's {STAGE_FIELD} field in GitHub: {', '.join(missing)}")

    def open(self, title: str, body: str) -> int:
        url = gh("issue", "create", "--repo", self.repo, "--title", title, "--body", body, "--label", LABEL).strip()
        self.add(int(url.rsplit("/", 1)[1]))
        return int(url.rsplit("/", 1)[1])

    def add(self, issue: int) -> None:
        gh("project", "item-add", self.project, "--owner", self.owner, "--url", self._url(issue))

    def stage(self, issue: int, stage: str) -> None:
        gh("project", "item-edit", self.project, "--owner", self.owner, "--url", self._url(issue),
           "--field", STAGE_FIELD, "--value", stage)

    def comment(self, issue: int, body: str) -> int:
        out = gh("api", f"repos/{self.repo}/issues/{issue}/comments", "-f", f"body={body}")
        return json.loads(out)["id"]

    def reactions(self, comment_id: int) -> list[tuple[str, str]]:
        out = gh("api", f"repos/{self.repo}/issues/comments/{comment_id}/reactions")
        return [(r["content"], r["user"]["login"]) for r in json.loads(out)]

    def answers(self, issue: int) -> list[tuple[int, str]]:
        """Comments that start with /answer, oldest first: (comment id, the answer)."""
        out = gh("api", f"repos/{self.repo}/issues/{issue}/comments", "--paginate")
        return [(c["id"], c["body"].strip()[len(ANSWER):].strip()) for c in json.loads(out)
                if c["body"].strip().startswith(ANSWER)]

    def new_issues(self, known: set[int]) -> list[dict]:
        out = gh("issue", "list", "--repo", self.repo, "--label", LABEL, "--state", "open",
                 "--json", "number,title,body", "--limit", "50")
        return [i for i in json.loads(out) if i["number"] not in known]

    def _url(self, issue: int) -> str:
        return f"https://github.com/{self.repo}/issues/{issue}"


def handoff_comment(from_agent: str, to_agent: str, verdict: str | None, doc_path: str, doc: str) -> str:
    head = f"**{from_agent} → {to_agent}**" + (f" · `{verdict}`" if verdict else "")
    text = doc if len(doc) < 6000 else doc[:6000] + "\n\n… (cut; full document in " + doc_path + ")"
    text = text.replace("@", "@\u200b")  # agent text must not notify people on GitHub
    return (f"{head}\n\n<details><summary>{doc_path}</summary>\n\n{text}\n\n</details>\n\n"
            "React 👍 or 👎 to rate this handoff.")


def sync_ratings(board, status) -> int:
    """Copy 👍 and 👎 on handoff comments into the feedback table. Returns new ratings."""
    new = 0
    # ponytail: one API call per posted handoff; batch through GraphQL if the board gets busy.
    for handoff_id, comment_id in status.rated_handoffs():
        for content, user in board.reactions(comment_id):
            if content in RATINGS:
                new += status.add_feedback(handoff_id, RATINGS[content], f"reaction:{user}:{content}")
    return new
