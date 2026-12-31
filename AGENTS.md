# content-factory

A Python 3.12 project managed with `uv`, and a web UI in React and TypeScript
built with Node and npm. The product is specified in `docs/spec.md`; terms are in
`GLOSSARY.md`.

## Layout

- `src/content_factory/`: the package. `cli.py` is the `content-factory`
  command.
- `src/content_factory/settings.py`: the settings module, the only code that
  reads configuration.
- `src/content_factory/startup_check.py`: what `serve` checks before it starts
  the worker and the bot. `__main__.py` is how it starts them.
- `src/content_factory/agent_run.py`: `run_role`, the one way to run an agent
  role through `claude -p`. `role_access.py` holds what a run may reach,
  `process_tree.py` stops the processes it started.
- `src/content_factory/voice.py`: the `voice` command; input, output, ledger
  and limits are described in `docs/voice.md`.
- `src/content_factory/sound_buying.py`: sound effects bought from ElevenLabs
  within the limits, in the same ledger. `freesound.py` is the only code that
  talks to Freesound. See [docs/sfx.md](docs/sfx.md).
- `src/content_factory/measure_episode.py`: wires the `measure-episode` command,
  described in [docs/measure-episode.md](docs/measure-episode.md).
- `src/content_factory/production/`: the production line. `steps.py` (one class
  per agent step), `runner.py` (order, rounds, saving, the question), `state.py`
  and `run_report.py` know nothing of the command line. `ports.py` is what they
  need from outside; `claude_agent.py`, `voice_shop.py`, `render_command.py`,
  `video_checker.py`, `run_store.py`, `report_files.py`, `preflight.py` and
  `console.py` provide it. `exclusive.py` gives one render at a time per
  `DATA_DIR` and `render_progress.py` writes its progress file. `episode.py`
  names the files; `roles.py` sets each role's model, time limit and whether it
  reads the web, `designs.py` what makes a design usable.
- `src/content_factory/pipeline/`: the resumable pipeline for steps 1 to 9, a
  LangGraph graph with one thread per idea. `pipeline.py` has its two
  operations, `submit` and `run`. `position.py`, `outcome.py`, `rules.py`
  (order, rounds, limits), `answers.py` (the owner's answers) and `choice.py`
  (priority) are pure. `graph.py`, `scheduler.py`, `executor.py`, `steps.py`,
  `desk.py`, `journal.py` and `progress.py` run them. `ports.py` is what it
  needs from outside, and `worker.py` runs it again and again. `command.py` is
  the one place that builds the real pipeline, for the `pipeline-worker` command
  that `serve` starts. The safety checker
  (`safety_checker.py`), the director's vision and script review
  (`director.py`, which also reviews the final video; `vision_workspace.py` is
  where it writes a vision), the script writer
  (`script_writer.py`), the sound producer (`sound_producer.py`), the animator
  (`animator.py`) and the post-producer (`post_producer.py`) are its roles, and
  the voice service (`voice_service.py`) and the sound service
  (`episode_sounds.py`, with `sfx_planner.py`, `sfx_plan.py`, `sound_library.py`
  and `free_sounds.py`) its buyers. `script_checks.py` checks a script before the
  director does. `casting.py` and
  `voice_list.py` hold the voice list and each serial's voices, and `delivery.py`
  what a retake may change.
  `intake.py` takes in ideas, submitted or found as files
  (`idea_files.py`). `vision_document.py` holds the format of `vision.md`, and
  `bible.py` writes the serial's bible from it and adds each accepted episode's
  section to it. `design_wait.py` ties a serial to its idea's design job and
  holds production until that job ends.
  It takes `pipeline.lock` in `DATA_DIR`, so one process runs it at a time, and
  turns LangSmith tracing off. `publishing_calendar.py` (pure) and
  `publishing_gate.py` hold publishing until its slot.
- `src/content_factory/analysis/`: the trend analysis, described in
  [docs/trend-analysis.md](docs/trend-analysis.md). `result.py`, `rules.py` and
  `escalation.py` are pure; `service.py` runs between two pipeline steps,
  `asking.py` takes the owner's request and `ports.py` is what they need from
  outside. `researcher.py` is the role; `command.py` wires it. The researcher's
  ideas are described in [docs/ideas.md](docs/ideas.md): `proposals.py` (their
  form in the result), `idea_rules.py`, `closeness.py` and `idea_document.py`
  are pure, `idea_keeper.py` asks for, checks and saves them, and `idea_store.py`
  touches the database and the files, `design_store.py` the design library and
  `thumbnails.py` builds and fetches video thumbnails.
- `src/content_factory/design_jobs/`: the design job, described in
  [docs/design-job.md](docs/design-job.md). `rules.py`, `questions.py` and
  `results.py` are pure; `service.py` runs one step after all other work,
  `asking.py` takes the owner's request and `ports.py` is what they need from
  outside. `team.py` is the three roles, `workshop.py` the folders and the move
  into `designs/`, `studio.py` the demo and its stills; `command.py` wires it.
- `src/content_factory/design_library/`: the design library, described in
  [docs/design-library.md](docs/design-library.md). `rules.py` is pure;
  `library.py` joins the stored entries with the usable design folders,
  `editor.py` makes the changes of the owner and the researcher, `images.py`
  checks an uploaded picture, `stills_maker.py` runs `render-design-stills` and
  `ports.py` is what they need from outside. `picture_folder.py` and `sources.py` touch disk; `command.py`
  wires the command. `stills.py` in the package root takes the stills from a
  video, for it and for the design job.
- `src/content_factory/trends/`: the trends in shared memory, described in
  [docs/trends.md](docs/trends.md). `model.py`, `identity.py`, `document.py`
  (the file format), `merge.py` and `batch.py` are pure; `store.py` touches disk;
  `for_roles.py` is the one way roles read trends. `slugs.py` names trend files
  and serial folders.
- `src/content_factory/postiz/`: the pipeline's publisher, described in
  [docs/publishing.md](docs/publishing.md). `publisher.py` decides, `client.py`
  is what it needs from Postiz and `http_client.py` the only code that talks to
  it.
- `src/content_factory/roles/`: the instructions of the ten roles:
  `director.md`, `script-writer.md`, `sound-producer.md`, `animator.md`,
  `post-producer.md`, `kit-builder.md`, and the four web roles
  `safety-checker.md`, `researcher.md`, `design-specifier.md` and
  `design-comparer.md`.
- `environment.py`, `files.py` and `locking.py`: the filtered environment,
  atomic writes and the file lock.
- `src/content_factory/video_check.py`: the checks behind `check-video`, and the
  picture-only silent check, with `ffmpeg.py`, `episode_files.py` and
  `report.py`. The episode files it reads and writes are described in
  `docs/episode-files.md`.
- `src/content_factory/backup/`: the `backup` and `restore` commands and the
  daily backup of `serve`, described in [docs/backup.md](docs/backup.md).
  `rules.py` is pure; `take.py`, `restore.py`, `daily.py` and `notices.py` run
  them; `database.py` is what they need from the database; `backup_folder.py`,
  `archive.py`, `data_folder.py` and `notice_adapters.py` touch disk and
  Telegram; `command.py` wires them.
- `src/content_factory/cleanup/`: the daily cleanup of `serve` and the
  `cleanup-preview` command, described in [docs/cleanup.md](docs/cleanup.md).
  `rules.py` is pure; `cleaner.py` and `schedule.py` run them; `candidates.py`
  reads the database, `episode_folder.py` and `record.py` touch disk;
  `command.py` wires them.
- `src/content_factory/collection/`: the daily collection of trend data in
  `serve`, described in [docs/collection.md](docs/collection.md). `rules.py` and
  `items.py` are pure; `schedule.py` runs them; `ports.py` is what they need from
  outside. `status.py` says where each source stands. One module per source
  (`hacker_news.py`, `google_trends.py`, `youtube.py`), `fetch.py` for their
  requests, `store.py` for the files; `command.py` wires them.
- `src/content_factory/background.py`: the thread on which `serve` runs the
  daily backup, cleanup and collection. `production/serial_lock.py` is the lock of a
  serial's folder.
- `src/content_factory/storage/`: pipeline state in Postgres. `records.py` (what
  goes in and out), `repositories.py` (the interfaces), `postgres.py` (the
  store, the only way to read and change the factory's state), `database_copy.py`
  (copies the whole database out and in for backups), `migrator.py` and
  `migrations/`. `usage_import.py` copies the voice ledger into it.
- `src/content_factory/decisions.py`: opens, answers and repeats decisions, and
  tells the notifiers. `notifiers.py` is their interface and `material.py`
  checks the path a decision is about.
- `src/content_factory/telegram/`: the Telegram bot, described in
  [docs/telegram.md](docs/telegram.md). `client.py` is what it needs from
  Telegram and `https_client.py` the only code that talks to it; `bot.py` runs
  the rounds of `outbox.py` and `inbox.py`; `command.py` wires the command.
- `src/content_factory/publish_confirmation.py`: the drafts not yet confirmed
  as published, and confirming one.
- `src/content_factory/api/`: the local API and the `serve` command, described in
  [docs/api.md](docs/api.md). `app.py`, `routes.py`, `middleware.py`, `site.py`
  (the built web UI beside the API) and `server.py` are the web layer; the rest
  knows nothing of the web framework. `trends.py` and `research.py` are the reads
  of the Memory page and `trend_links.py` ties ideas to trends. `file_rules.py`
  says which files may be shown, for `media.py` (an episode's) and `material_library.py` (a decision's).
  `publications.py` lists and confirms drafts. `web_build.py` finds the UI's files.
  `command.py` wires the command and names its child processes
  (`WORKER_COMMAND`, `BOT_COMMAND`), which `child_process.py` runs. Tests replace
  them from `tests/serve_fake.py`.
- `src/content_factory/serials.py`: paused episodes, open serials and the only
  way production code starts a serial.
- `web/`: the web UI, described in [docs/api.md](docs/api.md#web-ui). `src/` has
  `factory/` (the API's shapes, labels and what the pages need from outside),
  `adapters/` (HTTP and the tab's storage), `live/` (the event stream and
  reading again), `ui/` (shared parts of this app), `components/ui/` (shadcn/ui
  components), `lib/utils.ts` (their class helper), `owner/` (asking for the
  owner secret), `board/`, `inbox/`, `decisions/`, `memory/`, `designs/`, `usage/`,
  `routes.tsx` (the
  one list of pages) and `styles/theme.css` (the theme: colours of both schemes,
  radius and focus ring). `@/` means `web/src/`. `dev/` is the dev server's
  request check and proxy, `test/` the tests of the app. The build goes to
  `web/dist/`. `package.json`, `vite.config.ts`, `eslint.config.js`,
  `tsconfig.json` and `components.json` (shadcn/ui) are in the root.
- `tests/`: the pytest tests.
- `scripts/`: development helpers for lint, format, type check and tests.

## UI work

Follow the skill in `.claude/skills/no-slop-ui/`, a copy of
[no-slop-ui](https://github.com/LeoStehlik/no-slop-ui) (MIT) at commit
`50a6a729f009597b3d1b992af475c455bec777ba`; do not edit it. Accessibility,
security and what a page must do win over it.

- Build from shadcn/ui components and the variables of
  `web/src/styles/theme.css`, never from hard-coded or palette colours. Light and
  dark follow the system setting through CSS alone.
- Take components from the official shadcn/ui registry only. Add one only when
  the UI uses it.
- Use the `shadcn` MCP server in `.mcp.json`. It starts through `cmd`, so
  elsewhere than Windows, or without MCP tools, use the command line tool at the
  same version: `npx shadcn@4.24.1 add <component>` (also `search`, `view` and
  `docs`).
- Read every file it writes before keeping it. Make it import `cn` from
  `@/lib/utils`, and bring it in line with the skill and the theme as the
  components already there are (no rings, shadows, pills or press movement).
  Install the packages it imports that are missing.
- The Content-Security-Policy refuses injected `<style>` elements, so do not use
  components that add them, such as Dialog, Sheet, Select, Scroll Area, Sonner
  and Sidebar. The dev server sends no policy: check the built app through
  `serve`.

## Data folder

Generated content and the private content policy live only in `DATA_DIR` and
are never committed. The repository is public.

A `DATA_DIR` that is the repository or anywhere inside it is rejected, also
when it gets there through `..` or a link. From a worktree, this includes the
main checkout.

`agent-runs.jsonl` in `DATA_DIR` gets one line for every agent run attempt. Its
`run` field names the production run the attempt belongs to, or is `null`.

## Agent roles

Every caller of `run_role` says whether the role reads the web or comments:
`reads_web` is required and has no default. It must be true for a role that reads
web pages or viewer comments, including text collected or pasted by someone else.

| Role | Tools |
|---|---|
| `folder_only=True` | `Read`, `Grep`, `Glob` inside the working folder only, whatever `reads_web` says: no web, no shell, no writing |
| `reads_web=True` | `WebSearch`, `WebFetch`, and `Read`, `Grep`, `Glob` inside the working folder only: no shell, no writing or editing files, nothing else |
| `reads_web=False` | every built-in tool |

No role is ever asked for permission. A role with a shell has every tool call
approved without asking (`bypassPermissions`). A web role runs in Claude Code's
`--restricted` mode with `dontAsk`: web calls and reading inside the folder are
approved, everything else is denied at once and the run goes on. A web role
cannot save anything itself. It returns its result, and the pipeline saves it.

`folder_only` is the same confinement without the web, for a run that holds
something private and reads a stranger's text. The pipeline uses it for the
safety checker and the director's vision when the idea's saved origin is
`researcher` (`pipeline/role_inputs.py`): these run before the owner has approved
anything. The director then gets copies of what it needs in a temporary folder
and returns `vision.md` in its result
([adr/0016](docs/adr/0016-ideas-are-saved-with-the-analysis-and-a-failing-one-is-left-out.md)).
The owner's ideas are judged as described above. After the owner approves the
vision, the roles with a shell read it and what was written from it, so text that
came from the web can still reach them.

For a web role, the working folder is all it can read, so `run_role` raises
`ValueError` and starts nothing when the real location of that folder:

- is a drive or filesystem root;
- is, or contains, the home folder, Claude Code's configuration folder
  (`CLAUDE_CONFIG_DIR`, else `~/.claude`) or the repository (also the main
  checkout of a worktree);
- is inside Claude Code's configuration folder; or
- has a `.env` entry directly in it.

Give it a folder that holds only what it may read, and may send out: files deeper
inside, credentials included, are readable. Other folders below the home folder
are allowed. The safety checker gets a new empty temporary folder.

In the task of a web role, `@path` attaches no file
(`CLAUDE_CODE_DISABLE_ATTACHMENTS`), and a task that starts with `/` is sent after
a blank line, so it runs no command or skill.

`uv run python scripts/check_web_role.py` proves all of this on the real Claude
Code with made-up files. Run it after an update of Claude Code: the limit is
Claude Code's own, and the tests only check what is passed to it.

Claude Code's guard on deleting critical paths, such as the home folder or a drive
root, is on for every role. It covers only such paths. It is not a general
protection against deletion.

**What this does not protect against:**

- **A role with a shell has the rights of the account that starts it.** It can
  run commands, read, change or delete whatever that account can, and reach the
  network. It can also use tools that act beyond this run, such as scheduling
  cloud agents on the owner's claude.ai account or messaging other Claude Code
  sessions.
- **A web role can still be tricked** by text it reads (prompt injection). It can
  then send out what is in its task and its working folder, reach any web
  address, and return a misleading result.
- **Managed settings**, set by an administrator of the PC, still apply to a web
  role and could widen what it reaches. This has not been tried.
- **A result from a web role is therefore still untrusted** when it is passed to a
  role with a shell, which it can trick in turn.

Telling a role to treat what it reads as data lowers the risk but does not remove
it. For a role with a shell, the working folder is where it starts, not a
boundary.

Roles still run without the owner's Claude Code settings, CLAUDE.md files,
plugins and MCP servers, and only with the claude.ai plan sign-in. Variables
that look like credentials are removed from an agent's environment, and from
the render command's, on a best-effort basis: they are recognised by their names
and values, so one can slip through. Tests use `tests/fake_claude.py`, never the
real program.

## Importing a design

`uv run content-factory import-design <id> [--force]` copies from the ai-videos
project in `AI_VIDEOS_DIR` (an absolute path) into `DATA_DIR`:

| From `AI_VIDEOS_DIR` | To `DATA_DIR` |
|---|---|
| `styles/<id>/STYLE.md` | `designs/<id>/DESIGN.md` |
| `_shared/<id>/` | `designs/<id>/kit/` |
| `.claude/sfx/` | `sfx/` |

It needs `DATA_DIR` and `AI_VIDEOS_DIR` only, never writes to the source and
never deletes files in `DATA_DIR`. Links are not followed, and installed or
generated folders such as `node_modules` are skipped.

- If the design was changed in `DATA_DIR` since it was imported, the command
  stops and writes nothing. `--force` overwrites the changed design files.
- Changed sounds are always kept, also with `--force`, because every design
  shares them. To get the original back, delete the sound and import again.

The imported content is private: never commit it or use it as test data.

## Setup

From a fresh checkout, on Windows (PowerShell) or Linux:

1. Install `uv`: https://docs.astral.sh/uv/getting-started/installation/
2. Install ffmpeg, with ffprobe, and put both on `PATH`. The `check-video`
   command and the tests need them. Windows: `winget install Gyan.FFmpeg`, then
   open a new terminal. Linux: your distribution's package, for example
   `sudo apt install ffmpeg`.
3. `uv sync` (installs Python 3.12 if needed, and all dependencies)
4. Install Node, 22.22.2 or a later 22, 24.15 or a later 24, or 26 and up (see
   `engines` in `package.json`), with npm. Then `npm ci`.
5. `cp .env.example .env`
6. In `.env`, set `DATA_DIR` to an absolute path outside the repository. Leave
   a Windows path unquoted: `DATA_DIR=D:\content data`
7. `uv run content-factory init`

`init` creates the folders in `DATA_DIR` and needs no other setting. Commands
read `.env` from the current directory, so run them from the repo root.

## Database

Pipeline state is in Postgres 17, run by `compose.yaml`. It listens on
127.0.0.1:5433 only, and keeps running after a restart of the PC once Docker
runs. To set it up, with Docker (and its compose plugin) running:

1. In `.env`, set `POSTGRES_PASSWORD` to a password of letters and digits, and
   `DATABASE_URL` to
   `postgresql://content_factory:PASSWORD@127.0.0.1:5433/content_factory` with
   the same password.
2. `docker compose up -d --wait`
3. `uv run content-factory migrate`
4. `uv run content-factory import-voice-usage`

`migrate` applies the numbered files and then creates the tables of the
pipeline's LangGraph checkpoint saver, which are not numbered files.

The data is in a Docker volume. **`docker compose down -v` deletes it**;
`docker compose down` keeps it. Postgres takes the password only when it creates
the volume, so changing `POSTGRES_PASSWORD` later does not change it.

### Migrations

To change the schema, add the next numbered file to
`src/content_factory/storage/migrations/` (`0002_<name>.sql`). Never edit a
merged one: a database that applied it does not apply it again. `migrate` runs
all pending files in one transaction, so they hold no `BEGIN` or `COMMIT`.
Two files with the same number are refused.

### Test database

The tests need neither Docker nor your database, and never read
`DATABASE_URL`. `uv sync` installs a real Postgres with the
`pixeltable-pgserver` dev dependency. Each test process has its own server
(`tests/postgres_server.py`), so a run has one per worker. The first test that
needs it starts it (about 10 seconds) with its data in a pytest temp folder. It
listens on 127.0.0.1 without a password, and is stopped at the end, also when
the test run is killed. If it cannot start, those tests fail; they are never
skipped.

The `database` fixture is one migrated database per server, emptied for each
test. A test that changes more than rows (the schema, a trigger, a database
setting) marks itself `@pytest.mark.own_database` and gets a new one.
`empty_database` is a new one with nothing in it. The tests in
`tests/test_storage_rules.py` that expect a refusal share one of their own.

## Commands

| Task | Command |
|---|---|
| CLI | `uv run content-factory --help` |
| Check an agent run (uses a little of the owner's Claude plan; needs Claude Code signed in) | `uv run content-factory check-agent` |
| Check what a web role can reach (uses a little of the owner's Claude plan; needs Claude Code signed in) | `uv run python scripts/check_web_role.py` |
| Voice track of an episode ([docs/voice.md](docs/voice.md); spends ElevenLabs credits) | `uv run content-factory voice <serial> <episode>` |
| Make stills for ready designs without any ([docs/design-library.md](docs/design-library.md); renders, uses no paid service) | `uv run content-factory render-design-stills` |
| Check a rendered episode | `uv run content-factory check-video <episode folder>` |
| Make and measure one episode (uses the Claude plan and, after a typed `yes`, ElevenLabs credits) | `uv run content-factory measure-episode "<idea>"` |
| Bring the database up to date | `uv run content-factory migrate` |
| Send decisions to Telegram and take the answers, until Ctrl+C ([docs/telegram.md](docs/telegram.md)) | `uv run content-factory telegram-bot` |
| Run the factory: the API, the web UI, the pipeline worker and the Telegram bot, until Ctrl+C ([docs/api.md](docs/api.md); uses the Claude plan and spends ElevenLabs credits) | `uv run content-factory serve [--port N]` |
| Serve the API and web UI only: no steps, no Telegram | `uv run content-factory serve --api-only [--port N]` |
| Run the pipeline alone, as `serve` does in a child process (spends like `serve`) | `uv run content-factory pipeline-worker` |
| Ask for a trend analysis, which `serve` runs ([docs/trend-analysis.md](docs/trend-analysis.md); uses the Claude plan) | `uv run content-factory analyse-trends` |
| Back up `DATA_DIR` and the database ([docs/backup.md](docs/backup.md)) | `uv run content-factory backup` |
| List what the cleanup would delete ([docs/cleanup.md](docs/cleanup.md)) | `uv run content-factory cleanup-preview` |
| Restore a backup, or list them | `uv run content-factory restore [--from <name>] [--overwrite]`, `restore --list` |
| Copy the voice usage ledger into the database | `uv run content-factory import-voice-usage` |
| Tests | `uv run pytest` |
| Lint | `uv run ruff check` |
| Format check | `uv run ruff format --check` |
| Type check | `uv run mypy` |
| Lint helper | `uv run python scripts/lint.py` |
| Lint and apply safe fixes | `uv run python scripts/lint.py --fix` |
| Format (rewrites files) | `uv run python scripts/format.py` |
| Format check helper | `uv run python scripts/format.py --check` |
| Type check helper | `uv run python scripts/typecheck.py` |
| Test helper | `uv run python scripts/test.py` |
| Check all (lint, format check, type check, tests) | `uv run python scripts/check.py` |
| Build the web UI into `web/dist` (do it before `serve`) | `npm run build` |
| Web UI dev server | `npm run dev -- --port N` |
| Web UI tests | `npm test` |
| Web UI lint | `npm run lint` |
| Web UI type check | `npm run typecheck` |

The lint, format, type check and test helpers in `scripts/` cover Python only.

Tests run in parallel by default, on 4 workers, set by `addopts` under
`[tool.pytest.ini_options]` in `pyproject.toml`. To run everything in one
process:

`uv run pytest -n 0`

To run one test, without workers:

`uv run pytest -n 0 tests/test_init.py::test_help_lists_init`

### When to add a test

Add one for behaviour that no test would notice breaking: above all spending,
publishing, approvals, secrets, path and access checks, stored data, resuming
after a crash and stopping processes. Extend an existing test or its parameters
before writing a new one, and add a parameter only when it takes another path
through the code. Do not test the test helpers. Check a rule at the lowest layer
that has it, with one test that the layers above use it. A test that takes 2
seconds or more needs a reason: a real process, a real time limit or a real
render.

## The real run

In this order. Run every command from the repo root.

1. In `.env`, set `DATA_DIR`, `ELEVENLABS_API_KEY`, `ELEVENLABS_MONTHLY_CREDITS`
   and `VOICE_MAX_CREDITS_PER_TAKE`. Write the content policy to
   `DATA_DIR/policy/content.md`.
2. Adapt the `v6` design in `DATA_DIR/designs/v6`: its kit must read
   `public/words.json` as [docs/voice.md](docs/voice.md) describes it. Install
   the kit's packages and write `render.json`
   ([docs/measure-episode.md](docs/measure-episode.md#renderjson)). On Windows a
   bare `bash` can start WSL, so name the full path of the intended program.
3. `uv run content-factory check-agent`
4. Make the small first voice request described under "Not yet confirmed by a
   real request" in [docs/voice.md](docs/voice.md).
5. Try the render command by hand on a copy of an existing `v6` episode, with the
   placeholders filled in. It must create `out/<name>.mp4` with sound.
6. `uv run content-factory measure-episode "<idea>"`. Read the vision and the
   script before typing `yes`. It buys only when run in an interactive
   terminal; on Windows, not in Git Bash's own window.
7. After a pause, a `no`, or a failure whose cause you removed, run the same
   command again. For an unresolved voice row, run the `voice ... --resend`
   command it prints first. To start over, move or delete the serial folder.
8. The report is `DATA_DIR/serials/<slug>/episodes/ep-01/run/report.txt` (and
   `report.json`); the command prints its path.

## Dev server

`uv run content-factory serve --api-only --port N` serves the local API and the
built web UI on `http://127.0.0.1:N` until Ctrl+C (the factory gives each job its
own port from `factory/config.json` `ports`). It needs `DATA_DIR` and a migrated
database; see [docs/api.md](docs/api.md). Run `npm run build` first, or only the
API answers. Never leave out `--api-only` here: without it `serve` runs the real
factory, which spends credits and messages the owner.

To work on the web UI, run `serve --api-only` and next to it
`npm run dev -- --port B`. It listens on `127.0.0.1` only, fails if the port is
taken, and passes `/api` to
`http://127.0.0.1:<API_PORT>`. `API_PORT` is an environment variable, 8765 when
not set; it is not read from `.env`. When `serve` runs on port A:

- Linux and Git Bash: `API_PORT=A npm run dev -- --port B`
- PowerShell: `$env:API_PORT = "A"`, then `npm run dev -- --port B`

Vite runs one dev server per checkout.

## Validation

Run `bash factory/checks.sh`. It runs `npm ci`, then the npm scripts `lint`,
`typecheck`, `test` and `build`, then `uv sync --frozen` and pytest. Python's
lint, format check and type check run through a test, `tests/test_checks.py`.
The Python tests need neither Node nor `web/dist`.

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
