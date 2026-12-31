# The design library

The library lists every design and every proposed design, with a name, a
description and pictures. The **Designs** tab of the web UI shows it and is where
you change it ([api.md](api.md#designs)).

## Entries

An entry is stored in the database. It has the design id, which never changes,
and optionally a display name (the id without one), a description, a
[design brief](ideas.md#design-brief) and an origin, `researcher` or `owner`. A
proposed entry has a brief. Of the brief the API shows the addresses of its
references; the rest and the origin are stored only.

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

## Your changes

Each takes the owner secret.

- **Name and description** of any entry. The id never changes. A name that
  another entry has, archived ones included, is refused in any letter case. A
  blank description removes it.
- **Pictures**: add a reference picture or replace any picture by uploading one.
  Only a whole PNG, JPEG or WebP image is taken, judged by its content, of at
  most 8 MB and 40 million pixels. A design has at most 12 reference pictures.
- **Archive and restore**. An archived design is offered to neither the
  researcher, apart from its name and description, nor the director for a new
  vision. Its folder stays, so serials that use it go on. A design cannot be
  archived while it is being made or a serial waits for it. A restored one is
  ready, or proposed when it has a brief and no usable folder.
- **Propose a design**: a name, a description, look, colours, lettering, motion
  and up to 5 links. Pictures are added afterwards.
- **Build** a proposed design ([design-job.md](design-job.md#start-one)). One
  without a picture cannot be built.

## Proposals of the researcher

The [trend analysis](trend-analysis.md) adds proposed designs, with the
thumbnails of their reference videos as reference pictures. When none could be
fetched the entry has no picture and shows "Image missing".

## Pictures

Two kinds, shown apart: our own **stills** and **references**, each with the
address it comes from, or none when you uploaded it.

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
