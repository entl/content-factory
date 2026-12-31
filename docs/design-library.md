# The design library

The library lists every design and every proposed design, with a name, a
description and pictures. The **Designs** tab of the web UI shows it
([api.md](api.md#designs)). It is read only: no action of yours changes an entry
yet, and nothing creates a proposed, being-made or archived one.

## Entries

An entry is stored in the database. It has the design id, which never changes,
and optionally a display name (the id without one), a description, a
[design brief](ideas.md#design-brief) and an origin, `researcher` or `owner`. A
proposed entry has a brief. The brief and the origin are stored only; the API
does not show them.

A design placed by hand or imported needs no entry: every usable folder in
`DATA_DIR/designs` ([measure-episode.md](measure-episode.md#renderjson)) is
listed. Reading the library writes nothing.

The status shown is the first of these that holds:

1. A stored `archived` entry is archived.
2. A design with a usable folder is ready.
3. A stored `proposed` or `being_made` entry has that status.
4. A stored `ready` entry without a usable folder is not listed. Its row and its
   pictures stay until the folder is usable again.

A folder placed by hand appears when the page is next read. The live updates
follow the database, not the folders.

## Pictures

Two kinds, shown apart: our own **stills** and **references**, each with the
address it comes from.

```
DATA_DIR/design-pictures/<id>/
  stills/
  references/
```

The folder is backed up ([backup.md](backup.md)). Only PNG, JPEG and WebP files
are shown, and only when the file is there and no link leads to it.

A design that a [design job](design-job.md) publishes gets the 6 stills you
approved, and the brief's look as its description unless it has one.

## Making stills

```
uv run content-factory render-design-stills
```

It needs `DATA_DIR` and `DATABASE_URL` only, and handles every ready design
without a still. For each it uses the first source there is:

1. **The kit's demo**, `designs/<id>/kit/demo/`: a folder with what a silent
   render needs, as an episode folder has it. It is copied to a temporary folder
   and rendered there through `render.json` in `silent` mode, so the kit does not
   change. It waits for its turn like every render. A demo that is or holds a
   link is refused. No published or imported kit has a demo by itself; put one
   there to use it.
2. **An episode's video**: that of the newest episode which is `approved`,
   `draft_sent` or `published`, of a serial with this design, and whose video
   file is there. Nothing is rendered and the episode folder is not changed.

The 6 stills are from the middle of six equal parts, as in a design job. Size
and frame rate are not checked.

It prints one line per design: stills made, no source found, or failed with the
reason. A failure does not stop the others, and gives that design no pictures.
The exit code is 1 when any design failed, otherwise 0. Designs with stills are
left alone, so it can be run again. Only one run works at a time; a second one
stops with a message.

`serve` does not run it.
