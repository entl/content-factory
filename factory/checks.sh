#!/usr/bin/env bash
# The repo's checks. Exit 0 only when the branch is fit to review.
#
# The gate runs this script from the main checkout with the job's worktree as
# the working directory. Keep it fast, deterministic and non-interactive: no
# watch modes, no prompts, nothing that rewrites files.
#
# The project has no code or tooling yet, so this detects the usual stacks.
# Replace it with the project's exact commands once they exist.
set -euo pipefail

ran=0

if [[ -f package.json ]]; then
  if [[ -f package-lock.json ]]; then npm ci --prefer-offline --no-audit --no-fund
  elif [[ -f pnpm-lock.yaml ]]; then pnpm install --frozen-lockfile
  elif [[ -f yarn.lock ]]; then yarn install --frozen-lockfile
  else npm install --no-audit --no-fund
  fi
  for script in lint typecheck test build; do
    npm run --if-present "$script"
  done
  ran=1
fi

if [[ -f pyproject.toml || -f requirements.txt ]]; then
  if command -v uv >/dev/null && [[ -f uv.lock ]]; then
    uv sync --frozen
    uv run --frozen pytest -q || [[ $? -eq 5 ]]  # 5 = no tests collected
  else
    python -m pytest -q || [[ $? -eq 5 ]]
  fi
  ran=1
fi

if [[ $ran -eq 0 ]]; then
  echo "checks.sh: no package.json or pyproject.toml yet; nothing to check."
fi
