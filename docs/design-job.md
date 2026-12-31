# The design job

A design job turns a design brief into a design in `DATA_DIR/designs` that you
have approved. The brief is that of a proposed design of the
[library](design-library.md), or of an idea saved with one
([ideas.md](ideas.md#design-brief)). A serial that refers to it
[waits for it](#a-serial-that-waits).

## Start one

It starts in one of three ways, each an act of yours, and only saves the request;
the pipeline worker does the work. A job uses the Claude plan.

- **Build** beside a proposed design on the Designs tab
  (`POST /api/designs/{id}/build`).
- Approving the vision of a serial whose design is a proposed one with no
  unfinished job ([adr/0020](adr/0020-approving-a-vision-may-start-a-design-job.md)).
- **Create design** beside an idea in the Inbox that has a brief
  (`POST /api/inbox/{slug}/design`).

A proposed design has at most one unfinished job, shared by all ideas and serials
that refer to it. It needs a picture. Its job takes the entry's id as the
design's name, and its reference pictures are given to the specifier and the
comparer. Approval makes the same entry ready, with the 6 stills added and the
references kept. When you reject it the entry is archived; restore it to build it
again.

An idea's job: an idea has at most one job that is unfinished or approved. A
rejected one may be started again. The design's name is made from the brief's
look. When a folder of `designs/`, another job or a library entry has the name, in
any letter case, a number is added. The name is checked again when the design is
published. The job keeps its own copy of the brief.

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

## A serial that waits

A serial that starts while its idea's job is unfinished or approved is tied to
that job. A job rejected before then is ignored. A serial of a researcher's idea
that refers to a proposed design is tied to that design.

- While a referred proposed design has no picture, the idea stays in the Inbox,
  marked "Its design needs an image", and other ideas go first.
- When the design was archived or rejected before the vision was written, the
  director chooses among the ready ones.
- Approving the vision of an unbuilt design starts its build, unless one is open.
  The question says so, in the UI and in Telegram.

- The director writes the vision for that design and is offered no other. While
  the design is being made, it gets the design's name and the job's brief, and
  `## Design` says that the design is still being made.
- When you approve the vision and the design is approved too, production starts
  at once. Otherwise the serial waits: it stays at its vision, and the board shows
  `For the design <name> to be approved`. Telegram tells you once.
- The job's own questions and plan waits do not end the wait. Another serial may
  start and publish meanwhile ([spec.md](spec.md#6-decisions-and-escalations)).
- Once the design is approved, production starts by itself, with the name it was
  published under. The bible names that one, and the vision is not asked about
  again.
- If you reject the job, the serial asks you one question. **Approve** has the
  vision written again with an available design, **Request changes** does the
  same with your instructions, and **Reject** drops the serial. A job rejected
  before you approved the vision is asked about after that approval.

A design step still gives way to every other step, so a serial can wait long
while another one is produced. To end a wait, reject the job at one of its
questions.

### Choosing another design

When you approve a vision in the UI you can pick another design: a ready one, or
a proposed one, marked "not built". One without a picture cannot be picked, and
archived ones are not listed. The design the researcher suggested is marked when
the vision is for another. With the vision's own design, approving works as
above. With another, the director rewrites the vision for that design only and
you are asked again; nothing is built before the second approval. A job of the
design you left goes on, and the serial no longer waits for it. A design that
became unavailable meanwhile is refused with the reason. Telegram names the
design and offers no choice
([adr/0021](adr/0021-a-decision-can-carry-a-chosen-option.md)).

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

Publishing also passes the 6 stills you approved on to the
[design library](design-library.md), with the brief's look as the description. A
file that cannot be copied is tried again, and the job ends only then. Without
the kept stills the job ends all the same, and the entry has no pictures.

A job is `ready`, `running`, `waiting` (for the plan), `asking` (you), `approved`
or `rejected`. Its progress is saved after every step, so a restart repeats only
the step that was cut off.
