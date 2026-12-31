# Trend analysis

Every 3 days the researcher reads the newly collected data
([collection.md](collection.md)), searches the web and updates the trends
([trends.md](trends.md)). When it sees an opportunity it also writes ideas for
the inbox ([ideas.md](ideas.md)) and proposes designs for the
[design library](design-library.md). The code is in `src/content_factory/analysis/`.

## When it runs

The pipeline worker of `serve` runs it between two steps, never while a step
runs, and before the next step also when more are ready
([adr/0015](adr/0015-analysis-runs-between-steps-and-applies-as-a-whole.md)).

A scheduled analysis is due when none has ended yet, or 3 days after the last one
ended, whether it succeeded or failed and however it was started. The time is in
the database, so after any pause one analysis runs.

On a plan limit the same analysis waits until the reset, or 30 minutes when none
is named, and then runs. That is no failure and opens no decision. The wait holds
both ways: no pipeline role starts during it, and no analysis starts during a
step's wait. Publishing goes on. An analysis cut off by a stop or a crash runs
again after the restart.

## Starting it by hand

```
uv run content-factory analyse-trends
```

or `POST /api/trends/analysis` with the owner secret ([api.md](api.md)), which
**Run analysis now** on the Memory page of the web UI sends. Both
save a request that the worker picks up, also with the schedule off. A request
made while `serve` is off is kept. While an analysis is requested, running or
waiting, nothing more is saved: the command ends with code 1 and the API answers
409, both saying which it is.

## Limits and settings

| Setting | Default | Meaning |
|---|---|---|
| `TREND_ANALYSIS` | `on` | `off` stops the scheduled analyses, also one left waiting or cut off. Anything but `on` or `off` is refused at start |
| `TREND_ANALYSIS_MAX_TURNS` | `60` | The most turns of each attempt, passed as Claude Code's [`--max-turns`](https://code.claude.com/docs/en/cli-reference). Reaching it is a failure that is not retried |
| `MAX_WAITING_RESEARCHER_IDEAS` | `5` | The most ideas of the researcher that wait at once ([ideas.md](ideas.md#the-limit)). A whole number above 0 |
| `MAX_PROPOSED_DESIGNS` | `20` | The most proposed designs of the researcher that wait at once ([ideas.md](ideas.md#the-limit)). A whole number above 0 |

Each attempt also has 30 minutes. The researcher runs with the model `sonnet`.
Its attempts are in `agent-runs.jsonl` and `GET /api/usage`, with the role
`researcher`.

## What the role gets

It is a web role (see [AGENTS.md](../AGENTS.md#agent-roles)). Its working folder
is a new temporary folder, removed afterwards, that holds only:

- `collected/<source>/`: copies of the files newer than the newest one the last
  successful analysis read for that source, or all kept files without one. Newest
  files go first, up to 1,000,000 bytes in all. A file that does not fit is left
  out and never read later; the log says how many. Links are not followed.
- `trends/`: every valid active trend, fading ones included, and the archived
  ones in `trends/archive/`.
- `ideas/`: copies of the researcher's own earlier ideas, whatever their status,
  the newest 50.
- `designs/`: a file for each library entry with its name, description and
  status, and its pictures; only the name and description of an archived one.
- `collected/youtube/thumbnails/`: public thumbnails of up to 100 of the copied
  videos. They go with the folder, so none outlives its collection.

No video is downloaded. A thumbnail's address is built by code from a checked
video id on `i.ytimg.com`, never taken from collected text or the role's result;
it must be a JPEG of at most 500,000 bytes. One that fails is left out, and after
5 failures in a row no more are tried. The analysis goes on.

It never holds the owner's ideas, `DESIGN.md` files or the content policy: the
role reads the web, so what it is given could be sent out. The task says how many
more ideas and proposed designs can be saved. It holds no text from the data, the trends or the ideas.

An analysis without new files still runs, on web search and the trends.

## The result

Three lists: updates of the active trends (each may be marked to be archived),
trends to add or bring back, ideas and proposed designs without an idea. The whole result is refused when:

- a valid active trend has no update, or more than one;
- an update names a trend that is not active, an addition names one that is, or
  two entries are about one trend;
- an entry has no evidence, or an update only evidence that is already stored;
- a trend that is not `fading` is to be archived, or a `fading` one added;
- a date is in the future;
- there are more than 10 additions, or an entry has more than 10 evidence lines
  or 10 lines in a detail section;
- there are more than 10 ideas, or one breaks its form ([ideas.md](ideas.md#checks));
- a value breaks the format of a trend file, or an entry needs a damaged one.

A result refused by these rules or by its fixed form is retried once. An idea
that only fails a [check](ideas.md#checks) is left out, and the rest of the
result stands.

## Saving

An accepted result is stored in the database. Under `trends.lock`, the trend
changes, the ideas to keep, with their slugs and texts, and the proposed designs
are then computed and stored too, before the first file is written. The trend files are written after
every file they need was checked, then the proposed designs, with the thumbnails
of their reference videos as reference pictures, then the idea files, their rows with origin
`researcher` and their finished `idea` step runs. Only then has the analysis
succeeded. If the process stops or a write fails partway, the worker finishes
the same changes later without running the role, and each idea exists once. The
pipeline does not take such a file for one of the owner's. While another process
holds the lock, it is tried again.

## When it fails

No trend changes, the same files are read again by the next one, and an
escalation asks you, in Telegram and the UI. Its reason is written by code. The
cause is also saved with the analysis, for every failure, and the Memory page
shows it. While
one is open, no second one is opened; it holds back neither the schedule nor a
manual start.

| Answer | What happens |
|---|---|
| Approve | An analysis is requested |
| Request changes | One is requested with your instructions |
| Reject | Nothing until the next scheduled one |

When one is already requested, running or waiting, an answer starts no second
one, and its instructions are not used.

## What stays untrusted

Collected data and web pages are written by strangers. The role is told to treat
them as data, which lowers the risk but does not remove it. A tricked role cannot
change anything but the files in `memory/trends/`, new files in `memory/ideas/`
and new proposed designs: no value of its result is used as a path, command,
address to open or setting. Of a reference address only a checked video id is
taken. It can still save misleading trends and ideas, within the limits
above, and send what is in its folder to a web address. So trend and idea text
stays untrusted for whatever reads it.
