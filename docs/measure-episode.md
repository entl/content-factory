# Produce and measure one episode

```
uv run content-factory measure-episode "<idea>"
```

The command makes one episode from a one-line idea, with design `v6` and episode
`ep-01`, and reports what it used. Its only argument is the idea. It exits 0 when
the director approved the final video, and 1 otherwise: paused, declined,
stopped or failed.

The serial's folder name is made from the idea: a readable part and a hash of the
idea with its whitespace normalised. The same idea therefore always continues the
same run. **To start over with the same idea, move or delete the serial folder.**
A serial folder without run state is refused. Only one process can work on a run
at a time.

## Before it starts

No agent starts until all of this is there:

- `DATA_DIR`, `ELEVENLABS_API_KEY`, `ELEVENLABS_MONTHLY_CREDITS` and
  `VOICE_MAX_CREDITS_PER_TAKE`
- `designs/v6/DESIGN.md`, `designs/v6/kit/` and `designs/v6/render.json`
- `policy/content.md`
- ffmpeg and ffprobe

## Steps

| # | Step | Who | Result |
|---|---|---|---|
| 1 | Vision | Director | `vision.md` of the serial, or a stop |
| 2 | Script | Script writer, then director; at most 3 rounds | `script.md`, `lines.json` |
| 3 | Voice | Code, after your `yes` | `public/voice.mp3` and timings ([voice.md](voice.md)) |
| 4 | SFX | Sound producer | A sound for every `SFX` and `MUSIC` row, listed in `sfx_cues.json` |
| 5 | Animation | Animator | Episode sources, `public/captions.json`, `public/shots.json` |
| 6 | Post-production | Post-producer | Sound levels, `post.md` |
| 7 | Render | `render.json` command | `out/episode.mp4` |
| 8 | Automatic checks | `check-video` | `out/check/` ([episode-files.md](episode-files.md)) |
| 9 | Final review | Director | Approve, fix or stop |

A script round also ends without a director run when `lines.json` is invalid or
its take is over `VOICE_MAX_CREDITS_PER_TAKE`. A failed render, failed checks or
a "fix" from the director starts a video fix round: steps 5 to 9 again, with the
feedback. There are at most 2. When rounds run out, or the director says stop,
the run is finally stopped. Running an approved or stopped run again does no
step: it writes the report again and prints the outcome.

## The purchase question

If rows must be bought, the command shows the estimated credits, both credit
limits and the paths of `vision.md`, `script.md` and `lines.json`, and asks. Only
a typed `yes` buys. Anything else, or no input, buys nothing. The answer is not
saved: every run that would buy asks again. A `yes` covers only the rows shown.

Only what is typed after the question appears counts: earlier input is discarded.
When standard input is not an interactive terminal (piped, redirected, or a
scheduled task), nothing is bought, the command says why and exits 1, and the
same command in a terminal continues the run. No option bypasses this. On Windows
use PowerShell, Command Prompt or Windows Terminal: Git Bash's own window does
not count as a terminal.

A row that may have been paid for, but has no saved response, stops the run
before the question. Run the printed `content-factory voice <slug> ep-01
--resend`, which may charge it again, then run `measure-episode` again.

## Continuing

The run folder, `serials/<slug>/episodes/ep-01/run/`, holds:

| File | Content |
|---|---|
| `state.json` | The next step, rounds, renders, plan-limit waits and latest checks. Saved after every step, script round, render and check |
| `render-<id>.log` | The output of one render |
| `render-progress.json` | What the latest render is doing ([episode-files.md](episode-files.md)) |
| `report.json`, `report.txt` | The report |

Run the same command to continue. Finished steps are not repeated.

- **Plan limit:** the run is paused. The message gives the reset time, if known.
  It uses no round.
- **A role that times out, gives an invalid result, is not signed in or fails,**
  a missing `vision.md` or `post.md`, or incomplete SFX: the step stays open and
  is repeated by the next run. It uses no round.

## `render.json`

`DATA_DIR/designs/<id>/render.json`:

```json
{"command": ["C:/path/to/program", "{design}/tool", "{episode}", "{name}", "{mode}"]}
```

In each argument, `{design}` and `{episode}` are replaced by the absolute folders,
`{name}` by an output name, new for every render, and `{mode}`, which may be left
out, by `silent` or `final`. The command must create `<episode>/out/<name>.mp4`
and exit 0. A `final` render has sound; `measure-episode` renders only those. A
`silent` render, the animation alone, needs no sound and must not need any SFX
file, because the sounds may not exist yet.

This command is the one interface to every kind of kit. It is run as an argument list,
never through a shell, in the episode folder, with the environment agents get
(without what looks like a credential), and is stopped after 1 hour.

Only one render runs at a time in a `DATA_DIR`, so a render may wait first; the
wait does not count towards the hour. While it waits or runs, its progress is in
`run/render-progress.json` ([episode-files.md](episode-files.md)).

On success the file becomes `out/episode.mp4`. Otherwise it is removed, and the
end of the log goes into the fix round's feedback. A program that cannot be
started stops the run and uses no round. On Windows a bare `bash` can start WSL:
name the full path of the intended program.

## Report

Written whenever a run ends, covering all its invocations:

- outcome, current step and reason
- attempts and duration per role and requested model
- input, output, cache-read and cache-write tokens per role and reported model
- the number of attempts without usage data: their tokens are unknown, not 0
- ElevenLabs credits of requests for this episode's rows since the run began,
  and how many of them are estimates
- renders, their total time and how many failed
- script rounds and video fix rounds
- each plan-limit wait: step, start, reported reset time and resume time
- bytes used by the serial folder and by `out/episode.mp4`
- the latest automatic check results

The agent attempts are the lines of `agent-runs.jsonl` whose `run` is this run.
