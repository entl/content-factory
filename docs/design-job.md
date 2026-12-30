# The design job

A design job turns the design brief of an idea ([ideas.md](ideas.md#design-brief))
into a design in `DATA_DIR/designs` that you have approved. A serial does not wait
for it: an idea whose design is being made goes on through the pipeline as before.

## Start one

In the Inbox, press **Create design** beside an idea that has a usable brief, or
send `POST /api/inbox/{slug}/design` ([api.md](api.md#endpoints)). Nothing else
starts a job. It only saves the request; the pipeline worker does the work.

An idea has at most one job that is unfinished or approved. A rejected one may be
started again. The job keeps its own copy of the brief.

The design's name, which is its id, is made from the brief's look. When a folder
of `designs/` or another job has the name, in any letter case, a number is added.
The name is checked again when the design is published.

## Steps

One round runs these steps in order. The kit builder, which has a shell, never
reads a `DESIGN.md` you have not approved.

1. **Specification.** The `design-specifier` role reads the brief and its
   references on the web and returns `DESIGN.md`, which needs the sections
   `## Look`, `## Colours`, `## Lettering`, `## Motion`, `## Story pattern` and
   `## Using the kit`, each with text.
2. **Text approval.** You read `DESIGN.md` and approve it, ask for changes or
   reject the job. It is asked only when the text differs from the one you last
   approved, so a round that changes only the kit does not ask.
3. **Kit.** The `kit-builder` role, with a shell and no web, writes `kit/` with
   `kit/README.md`, `render.json` ([measure-episode.md](measure-episode.md#renderjson))
   and a short demo episode in `demo/`. It gets exactly the text you approved.
4. **Demo.** Code checks the kit: the folder is a usable design, `render.json`
   has `{name}` and not the job folder's path, and nothing of it is a link. It
   renders the demo through `render.json` in `silent` mode, one render at a time
   with all others, and takes 6 stills spread evenly over it. The video must be
   1080x1920 at 30 fps.
5. **Comparison.** The `design-comparer` role sees the stills and `DESIGN.md`
   only, and returns for the brief and each reference what matches and what
   differs, or that it could not be opened. It informs you and starts nothing.
6. **Approval.** You are asked about the design.

A kit that fails its check, its render or the video check goes back to the kit
builder with the reason, at most 2 times in a round. Then you are asked.

## Your answers

Both questions are in Telegram and in the UI. The text approval shows `DESIGN.md`
whole, as plain text; the program opens none of its addresses. Telegram sends a
long one as a document. The design approval shows `DESIGN.md`, `comparison.md`
and the 6 stills.

| Question | Approve | Request changes | Reject |
|---|---|---|---|
| Text approval | Build the kit from this text | A new text with the instructions | End the job |
| Design approval | Publish the design | Another round with the instructions | End the job |
| Rounds used up | Accept the text, or the design, as it is | A new set of rounds with both instructions | End the job |
| A step failed | Run the step again | Run it again with the instructions | End the job |

`DESIGN_MAX_ROUNDS` (default 3) is the number of rounds in one set, the first
design included, whichever question the changes answer. Changes requested on the
last round ask how to go on. When the fix rounds are used up, the step that runs
again is the kit step, with new fix rounds and the last reason. A failed demo
step with instructions goes back to the kit builder, which is who can act on
them. Changes asked at the text approval are added to the earlier ones, which no
kit was built with yet; accepting the text keeps them all.

## When it runs

The job runs in the pipeline worker, after all other work: a design step starts
only when there is no episode, vision or publishing work that can be done now.
A step that runs is not interrupted, so it can hold production up until it ends:
the kit builder has 2 hours, the web roles 30 minutes. Your answers are applied,
and an approved design is published, also while production is busy. Several jobs
run oldest first. A job that waits for you holds nothing up.

On a plan limit the job waits for the reset. It uses no round and asks nothing,
and the wait holds steps, the trend analysis and design jobs alike.

## Folder and status

```
design-jobs/<job>/
  work/             DESIGN.md  kit/  render.json  demo/  stills/
  material/         round-N-text/ and round-N/: what you were shown
designs/<id>/       DESIGN.md  kit/  render.json, after approval only
```

The kit builder works in `work/`, apart from what you were shown, so it does not
come across a text you did not approve. `DESIGN.md` is written there only once
approved.

A design moves to `designs/` in one rename, so it is never there in part, and an
existing folder is never written to. `DESIGN.md` is the text you saw. When a job
ends, approved or rejected, its working files are deleted and only `material/`
stays, so that past decisions still show. The folder is backed up like `designs/`
([backup.md](backup.md)).

A job is `ready`, `running`, `waiting` (for the plan), `asking` (you), `approved`
or `rejected`. Its progress is saved after every step, so a restart repeats only
the step that was cut off.
