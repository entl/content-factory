# content-factory

The project is just getting started: no code, dependencies or dev server yet.
Update this file as they appear.

## Setup

A fresh checkout needs nothing yet. When dependencies are added, list the
install command and any env files to copy here.

## Dev server

None yet. When one exists, document how to start it on a given port (the
factory gives each job its own port from `factory/config.json` `ports`).

## Validation

Run `bash factory/checks.sh`. It runs lint, typecheck, test and build for
whatever stack is present (Node via `package.json`, Python via
`pyproject.toml`/`requirements.txt`) and passes when there is nothing to check.

## Software factory

`/factory run` builds every open GitHub issue labeled `factory` through
intake → spec → build → gate → review → approve, one PR per issue. State is in
`factory/jobs/` (gitignored); `factory/bin/job` is its only writer. Checks:
`factory/checks.sh`. Dashboard: `cd factory && python3 -m http.server`, then
open http://localhost:8000/dashboard.html.

Each job works in its own git worktree, a full checkout of the repo at
`.worktrees/<job-id>` (gitignored). A tool run from the repo root that doesn't
read `.gitignore` sees those copies too; exclude `.worktrees/` in its config.

On Windows, `python3` must resolve to a real Python 3.10+ in Git Bash (not the
Microsoft Store stub), and files must stay LF (`.gitattributes` enforces it).
