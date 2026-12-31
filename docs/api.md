# Local API

`content-factory serve` is the one command that runs the factory: this API for
programs on this PC, with a [web UI](#web-ui), the pipeline worker and the
[Telegram bot](telegram.md). It listens on `127.0.0.1` only, which nothing
changes.

## Set it up

1. Start the database with Docker first, and migrate it (see
   [AGENTS.md](../AGENTS.md)). `serve` starts neither Docker, Postgres nor
   Postiz. Set `DATA_DIR`, run `uv run content-factory init`, write the content
   policy and the voice list ([voice.md](voice.md)), sign in to Claude Code,
   install ffmpeg, and set up [Telegram](telegram.md) and
   [Postiz](publishing.md).
2. To add ideas and answer decisions, make an owner secret:

   ```
   uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   Set it as `API_OWNER_SECRET` in `.env`. It has at least 32 characters. Without
   it everything can be read and nothing written.

An agent role with a shell can read `.env`, and so use the secret
([spec.md](spec.md) section 3 accepts this for such roles).

## Run it

```
uv run content-factory serve [--port N]
```

The port is 8765 unless you name another.

### What is checked first

Before the worker and the bot start, `serve` checks everything they need:

- the settings `DATA_DIR`, `DATABASE_URL`, `ELEVENLABS_API_KEY`,
  `ELEVENLABS_MONTHLY_CREDITS`, `VOICE_MAX_CREDITS_PER_TAKE`,
  `SFX_MAX_CREDITS_PER_EPISODE`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_ID`,
  `POSTIZ_URL` and `POSTIZ_API_KEY`, and `PUBLISH_HOUR`,
  `MAX_UNPUBLISHED_DRAFTS`, `API_OWNER_SECRET` and `BACKUP_DIR` when set;
- that the data folder exists, is writable and holds `policy/content.md` and a
  usable `voices.json`;
- that the database can be reached and is migrated;
- that Claude Code is installed and signed in with the Claude plan (no role
  runs);
- that ffmpeg and ffprobe are found;
- that Telegram accepts the token (`getMe`);
- that Postiz answers and has exactly one usable TikTok channel.

Every problem is listed at once, one `error:` line each, without any setting's
value. A check that depends on a reported one is left out. With any problem
nothing starts and the exit code is 1. A service that does not answer is given up
on after 30 seconds. The ElevenLabs key is only checked for its form: no request
goes to ElevenLabs at startup.

A missing `API_OWNER_SECRET` is only a warning, and `FREESOUND_API_KEY` is
optional ([sfx.md](sfx.md)).

### What is spent

Then every start says that ElevenLabs credits are spent without asking, for each
voice take of an accepted script and for each sound with no free match, and shows
the three limits. It does not wait for an answer. Those limits stay in force
until `serve` stops: a change in `.env` counts after a restart.

### Stopping

It runs until you press Ctrl+C. Ctrl+C, Ctrl+Break and SIGTERM end the worker,
the bot and everything they started, within 10 seconds. A step that was cut off
resumes at the next start, and may repeat the work it had done. When the worker
or the bot ends by itself, `serve` says which and keeps the rest running; it
does not restart it.

### The API alone

```
uv run content-factory serve --api-only [--port N]
```

It starts neither the worker nor the bot, needs only `DATA_DIR` and a migrated
database, and buys nothing. No steps run and Telegram is off: ideas you add stay
in the inbox.

### The daily backup

While it runs, `serve` also takes the daily backup into `BACKUP_DIR` and tells
you when that fails or `BACKUP_DIR` is not set; see [backup.md](backup.md). An
invalid `BACKUP_DIR` stops it at the start.

Next to the daily backup, `serve` deletes the intermediate files of episodes
published 7 days ago or longer: soon after it starts, then daily. See
[cleanup.md](cleanup.md).

With `--api-only` the backup and the cleanup run too, as they need no worker and
spend nothing. The backup's notices then go to the log only, as Telegram is off.

### The daily collection

Without `--api-only`, `serve` also collects trend data from free sources into
`DATA_DIR/collected`; see [collection.md](collection.md). With `--api-only` it
collects nothing and deletes no collected data.

## Endpoints

Under `/api`, all answers except media files and events are JSON.

| Request | Answer |
|---|---|
| `GET /api/board` | The worker's state and every serial with its episodes |
| `GET /api/serials/{slug}` | A serial's board entry, its own `step_runs` and its open `decisions` |
| `GET /api/serials/{slug}/episodes/{number}` | An episode's board entry, `step_runs`, open `decisions`, `publications`, `draft_attempt` and `render` |
| `GET /api/serials/{slug}/episodes/{number}/media` | The files that can be previewed: path, size, content type |
| `GET /api/serials/{slug}/episodes/{number}/media/{path}` | One of them; byte ranges work |
| `GET /api/decisions` | The open decisions |
| `GET /api/decisions/{id}` | One decision, open or answered |
| `GET /api/decisions/{id}/material` | The files of a decision's [material](#material) |
| `GET /api/decisions/{id}/material/{path}` | One of them; byte ranges work |
| `GET /api/publications/unconfirmed` | The sent drafts not yet confirmed as published |
| `GET /api/inbox` | The ideas not yet started, oldest first, each with its `origin` (`owner` or `researcher`), `design_brief` (whether it has a usable one), `design_job` (the newest one, or null), `design_needs_image` (the proposed design without a picture that holds it, or null) and `trends` ([see below](#trends-and-research)) |
| `GET /api/trends` | The [trends](trends.md) and the ideas made from them ([see below](#trends-and-research)) |
| `GET /api/research` | Where the [trend analysis](trend-analysis.md) and the [collection](collection.md) stand ([see below](#trends-and-research)) |
| `GET /api/design-jobs` | Every [design job](design-job.md), the unfinished ones first, oldest first, then the approved and rejected ones, newest first: `id`, `name`, `idea_slug`, `design_id` (of the library; one of the two is null), `status`, `step`, `round`, `waiting_for` (`production`, `plan`, `owner` or null), `waits_until` and `decision_id` |
| `GET /api/designs` | The [design library](design-library.md), by display name ignoring case ([see below](#designs)) |
| `GET /api/designs/{id}/pictures/{picture id}` | One picture of a listed entry |
| `GET /api/decisions/{id}/designs` | For a vision's approval `selected`, `suggested` (by the researcher, or null) and `options` with `id`, `name`, `built` and `available`; else null |
| `GET /api/usage` | This UTC month's [use](#usage) of Claude and ElevenLabs, and the disk space |
| `GET /api/events` | Live updates |
| `GET /api/openapi.json` | The exact form of every request and answer |
| `POST /api/inbox` | Adds an idea |
| `POST /api/inbox/{slug}/design` | Starts a [design job](design-job.md): 202 with the job; 200 with the one that is unfinished or approved; 404 for an unknown idea; 409 when the idea has left the inbox or has no usable brief |
| `POST /api/decisions/{id}/answer` | Answers a decision |
| `POST /api/designs` | [Proposes a design](design-library.md#your-changes): `name`, `description`, `look`, `colours`, `lettering`, `motion` and `links`; 201 with its `id` |
| `POST /api/designs/{id}` | Sets `name` and `description` |
| `POST /api/designs/{id}/pictures` | Adds a picture; the request's body is the file |
| `POST /api/designs/{id}/pictures/{picture id}` | Replaces it with the body |
| `POST /api/designs/{id}/archive`, `.../restore` | Archives or restores |
| `POST /api/designs/{id}/build` | Starts a [design job](design-job.md): 202 with the job; 200 with the unfinished one |

A change of the library is 404 for an unknown design or picture, 409 when it is
refused, such as a name in use, and 422 for what is no usable picture.
| `POST /api/publications/{id}/confirm` | Confirms that a draft was published |
| `POST /api/trends/analysis` | Requests a [trend analysis](trend-analysis.md): 202, or 409 while one is requested, running or waiting |

### What the board says

The worker is `running`, `stopped` (it ended by itself; start `serve` again) or
`not_connected` (`serve --api-only`: there is none). Each serial, episode and idea has:

- `current_step`: the step run started last, or null.
- `activity`: the step runs that are running, at most two. Empty without a
  running worker, so a step that was cut off is not shown as active.
- `waiting`: null, or what it waits for, by `kind`: `decision` (with
  `decision_id` and `subject`), `step` (with `waiting_reason` and
  `waits_until`, as when the Claude plan is used up), `design` (with `design`,
  the name of the [design](design-job.md#a-serial-that-waits) a serial waits
  for; nothing is asked of you) or `paused` (a question about an earlier episode
  is open). An open decision comes first.

An approved episode that the publishing calendar holds
([publishing.md](publishing.md)) is `approved` and waits for nothing here.

An episode also has:

- `draft_attempt`: the state and start of the latest try to send its draft, or
  null. Unless it is `refused`, the draft may be in TikTok, also while there is no
  publication.
- `render`: the render that waits for its turn or runs, from
  `run/render-progress.json` ([episode-files.md](episode-files.md)), without the
  log. Null when the episode has no activity. An old `updated_at` means the
  render was killed.

### Trends and research

`GET /api/trends` answers with `active`, `archived` and `unreadable`. A trend has
`id` (the same for every name of the trend, for links), `name`, `stage`,
`last_seen`, `evidence` (`seen`, `address`, `text`) and `ideas`: every
researcher's idea whose file lists the trend, with `slug`, `status` (`inbox`,
`started` or `dropped`) and `serial_slug` (null unless started). `unreadable`
names each damaged file with `name`, `archived` and a `reason` that holds none of
its content.

In `GET /api/inbox`, `trends` lists those a researcher's idea was made from:
`id`, `name` and `state` (`active`, `archived` or `not_found`). It is empty for
the owner's ideas.

`GET /api/research` has two parts.

`analysis`:

- `unfinished`: null, or `status` (`requested`, `running` or `waiting`), `origin`
  (`owner` or `schedule`), `requested_at` and `waits_until` (when the plan wait
  that holds it ends, else null);
- `last`: null, or the one that ended last, with `status` (`succeeded` or
  `failed`), `ended_at`, `failure_reason` (null also for a failure from before
  reasons were saved), `decision_id` and `decision_open`;
- `scheduled`: whether `TREND_ANALYSIS` is on;
- `next_due`: when the next scheduled one is due, never before a plan wait ends;
  null with the schedule off;
- `worker`: as on the board.

`sources` has one entry for each source: `name`, `state`, `newest` (when its
newest saved collection was made, or null), `next_due`, `missing_setting` and
`failure`.

| `state` | Meaning |
|---|---|
| `off` | A setting is missing; `missing_setting` names it, never its value |
| `failing` | The last attempt since `serve` started failed; `failure` says why and `next_due` is the next try |
| `ok` | The newest collection is less than 24 hours old and nothing failed since |
| `not_checked` | Due, with no attempt known since the start; `next_due` is null when nothing was ever saved |
| `not_running` | This process collects nothing (`--api-only`) |

`next_due` is also null for `off` and `not_running`.

### Usage

The answer holds `month` (`YYYY-MM`, UTC) and three parts:

- `claude.records`, from `agent-runs.jsonl`: `runs`, the newest 100 attempts
  started this month, each with `started_at`, `role`, `model`, `attempt`,
  `duration_seconds`, `outcome`, `input_tokens` and `output_tokens`; `totals`
  over all of the month's attempts (`runs`, `outcomes`, `duration_seconds`,
  `input_tokens`, `output_tokens`, `runs_without_tokens`); and `skipped_lines`,
  the lines of the file that cannot be used, of any month. Input tokens include
  those written to and read from the cache. Tokens of a record without usage
  figures are null, as are totals that no attempt has figures for.
- `claude.waits`: every step of the pipeline that waits on the plan limit, with
  `step` and `waits_until`. A time that has passed means that no worker has
  resumed the step yet. Waits of `measure-episode` are not listed.
- `elevenlabs`: `used` credits as the buyers count them, from
  `voice/usage.jsonl`; the `limit` (`ELEVENLABS_MONTHLY_CREDITS`, null when not
  set); and `left`, null without a limit and never below 0.
- `disk`: `free_bytes` and `total_bytes` of the drive that holds `DATA_DIR`.

A missing file means nothing recorded yet. When a file or the disk cannot be
read, or a ledger line makes the buyers refuse it, `claude.records`,
`elevenlabs.used` or `disk` is null and the rest is complete.

### Adding an idea

```
POST /api/inbox
{"text": "A fox who keeps a lighthouse"}
```

The text is trimmed, its line endings become LF, and it has at most 4000
characters. The answer holds the idea's `slug` and `status`: 201 when it was
added, 200 when it was there already, also when only its whitespace differs.
It is always an `owner` idea ([ideas.md](ideas.md)); no origin is taken.

### Answering a decision

```
POST /api/decisions/12/answer
{"answer": "request_changes", "instructions": "Make the fox older"}
```

`answer` is `approve`, `reject` or `request_changes`. `instructions`, at most
4000 characters, goes with `request_changes` and only with it. `design`, with
`approve` of a vision only, names another design to
[rewrite it for](design-job.md#choosing-another-design); one that cannot be chosen
any more is 409. The answer holds
the `decision` as stored and `recorded`. The first answer wins, from here or from
Telegram: `recorded` is false when it was decided before, and `decision` shows the
answer that counts.

### Material

A decision is about one file or folder in `DATA_DIR`, or nothing. The listing
has `state` (`none`, `missing`, `empty` or `found`), `files` with `path`, `size`
and `content_type`, and `truncated`. A single file and a folder look the same: a
file's `path` is its name, a folder's files have paths within it. At most 1000
entries of a folder are looked at, and `truncated` says that there were more. An
unknown decision is 404; missing and empty material are not errors.

Served are the types of [media](#media), and `.md` and `.txt` as
`text/plain; charset=utf-8`. Other files are listed with a null `content_type`
and not served, and every file that is not in the listing is 404.

Each request checks again, so what changed since the decision was opened is
refused too:

- Links and junctions are never followed, also when the material or a folder
  above it has become one.
- `run`, `node_modules` and names starting with a dot are neither listed nor
  served, in any letter case, at any depth, also as part of the material's path.
- Files are sent with `Cache-Control: no-cache` and
  `Content-Security-Policy: default-src 'none'; sandbox`.

### Designs

Each entry of the [library](design-library.md) has `id`, `name` (the id without a
display name), `description` or null, `status` (`proposed`, `being_made`,
`ready` or `archived`), `links` (the addresses of its brief), `job` (the newest
design job that builds it, or null) and `pictures`, each with `id`, `kind`
(`still` or `reference`) and `source` (a reference's address, or null).

A picture is found by its entry and its id, never by a path from the request.
Served are PNG, JPEG and WebP files, with the headers of [material](#material).
It is 404 for an unknown entry or picture, a picture of another entry, an entry
that is not listed, a missing file, a file reached through a link, a file name
that is not plain and any other type.

### Confirming a draft

```
POST /api/publications/3/confirm
```

It marks the publication and its episode as published, as the button in Telegram
does. Confirming again is 200 and changes nothing. An unknown id is 404.

### Media

Only `.mp4`, `.webm`, `.wav`, `.mp3`, `.png`, `.jpg`, `.jpeg` and `.webp` files of
an episode in the database are served. HTML and SVG are not, because they could
run scripts on the service's origin. Nothing under `run/` or `node_modules/` is
served, and no link is followed out of the episode's folder.

## Live updates

`GET /api/events` is a server-sent event stream. It sends a `changed` event when
it connects and after every change, and a comment while nothing changes. The
event says only that something changed: read again what you show.

The database is read every 2 seconds, so changes by the worker and the Telegram
bot are seen too. The stream stays open while the database is unreachable.
A change of `agent-runs.jsonl` or `voice/usage.jsonl`, also its creation, sends
`changed` too; only their size and modification time are looked at. So does a
change of where a source of the collection stands, such as when it starts or
stops failing. Changes of other files, such as a render's progress, a new media
file or a trend file edited by hand, send no event, and neither does the free
disk space.

## Web UI

`serve` gives the built app on the API's own address: the Board at `/` (every
serial with its episodes), the Inbox at `/inbox` (the ideas not yet started, and
a form to add one; the researcher's are marked; an idea with a design brief has a
button that starts a design job, one held back because its design needs an image
links to it, and every design job is listed; a researcher's
idea links to its trends), Decisions at `/decisions`, Memory at `/memory`
([see below](#the-memory-page)), Designs at `/designs` (the
[design library](design-library.md): name, description, status, our stills and
apart from them the references with a link to each source; "Image missing" for an
entry without a picture; archived ones under "Archived"; you edit, upload,
archive, restore, propose and build there) and Usage at `/usage` (Claude runs
and plan waits, ElevenLabs credits and disk space of this UTC month). All update
themselves over the event stream, Usage also reads again every minute, and the
navigation shows how many decisions are open.

The UI is built from shadcn/ui components and follows the system's light or dark
setting. It has no switch of its own. The Content-Security-Policy below rules out
components that inject styles.

Decisions lists each open decision with its material and takes the answer; a
vision's approval has a list of designs to choose from. Text
is shown as written, without Markdown. A decision answered there or in Telegram
stays on the page as decided until you leave it. Material is read when a decision
first appears; reload the page to see files that changed since. Below are the
drafts to confirm as published.

#### The Memory page

It shows the research status and, apart from it, the active and the archived
trends with their evidence and ideas. **Run analysis now** asks for a
[trend analysis](trend-analysis.md), which uses the Claude plan; it takes the
owner secret and is disabled while an analysis is unfinished. An idea in the
inbox links there, a started one names its serial and links to the board. An
evidence address is a link, named by its host, only when it is `http` or `https`.

Build it once, and again after a change, from the repository's root:

```
npm ci
npm run build
```

Without `web/dist`, `serve` says so at its start and only the API answers. A
build made while it runs is picked up.

- Every path outside `/api` without a file extension gives the app, which shows
  "Page not found" for a page it does not have. A file that does not exist is 404.
- Only files inside `web/dist` are served, and no link leads out of it.
- The app's page is sent with `Cache-Control: no-cache`. Everything outside `/api`
  has a Content-Security-Policy that allows only the own origin and no framing.

To add an idea, answer, confirm or change the design library, type the owner secret into the page. It is
kept in the tab's `sessionStorage`: it survives a reload, goes when the tab
closes, and is sent only in the `Authorization` header of writes. A wrong one is
forgotten and asked for again; "Replace secret" changes it.

The rules under [Who may ask](#who-may-ask) cover the app too. So a link to it on
another site is refused with 403, while a typed address or a bookmark works.

Each open tab holds one connection for live updates, and a browser allows one
server six, so with about six tabs open further loads wait.

The dev server ([AGENTS.md](../AGENTS.md#dev-server)) applies the same rules with
its own port before it passes a request on.

## Who may ask

Every request is checked, and refused with 403 unless:

- `Host` is `127.0.0.1:<port>` or `localhost:<port>`,
- `Origin`, when sent, is `http://` and one of those, and
- `Sec-Fetch-Site`, when sent, is `same-origin` or `none`.

So a web page of another origin can neither read nor write. No CORS header is
ever sent, and the interactive API pages are off.

Every method but GET and HEAD needs `Authorization: Bearer <API_OWNER_SECRET>`:
401 without it or with a wrong one, 403 when no secret is configured. There is no
sign-in and no HTTPS, so this is for this PC only.

## Errors

| Status | Meaning |
|---|---|
| 401, 403 | See "Who may ask" |
| 404 | There is no such thing, or the file may not be served |
| 409 | An idea file with this name holds another text |
| 422 | The request is not of the expected form, or a text is blank, too long or holds what cannot be stored |
| 503 | The database cannot be used; the log names the kind of error |

The command ends with one `error:` line when:

| Message | What to do |
|---|---|
| `missing settings: ...` | Set the named variables in `.env` |
| `API_OWNER_SECRET must be at least 32 characters` | Make a longer one, or remove it |
| `cannot connect: ...` or `the database is not migrated` | Start the database, or run `migrate` |
| `cannot use port ...` | Stop what uses the port, or give another with `--port` |
