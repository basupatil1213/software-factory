# Security

The factory runs code written by AI agents on your machine. Its defences are described in the README under [Safety](README.md#safety).

## Reporting a problem

Please report a way past the guard, the sandbox, the verdict check or the merge rules privately, not in a public issue:

- On a public copy of this repo, use "Report a vulnerability" on the Security tab.
- While the repo is private, message the repository owner on GitHub.

Include the command or input, what it reached, and the system it ran on.

## Known limits

- On Linux, bubblewrap hides secret folders (`~/.ssh`, `~/.aws` and others) but not secret-named files inside a repo. Agents' own tools refuse those files; commands the agents start can read them. macOS blocks both.
- Native Windows has no sandbox the factory can use, so the factory refuses to run there. Use WSL2.
- Anyone with a login to a shared team database sees every item's title, owner and open question.
- Agents use your Claude access, and their output can include anything they read in your repos.
