# Ideas

An idea is a high-level inspiration for a serial ([GLOSSARY.md](../GLOSSARY.md)).
The inbox is filled by the owner and by the researcher, during its
[trend analysis](trend-analysis.md). Each idea is a text file
`DATA_DIR/memory/ideas/<slug>.md` and a row in the database with its origin:
`owner` or `researcher`. Ideas from the API and files placed by hand are the
owner's. An owner's idea is any non-blank text; this page's format is the
researcher's.

## The researcher's idea file

Code writes it from the researcher's result. It has fixed headings, and every
value is one line behind its label: line breaks become spaces, so no text of the
researcher can add or imitate a heading or an entry. A made-up example:

```markdown
## Idea

- Inspiration: A lighthouse keeper who collects lost sounds
- Why now: Short clips about quiet night jobs are spreading

## Trends

- Trend: Night shift diaries

## Design

- Design: v6
```

The file is never changed, and an existing file is never overwritten. The slug is
made by code from the inspiration, the analysis and the idea's place in its
result, and ends in `-r`, so it never equals the slug of an idea from the API.
When a file or an idea has it already, a number is added.

## Designs of ideas

An idea names one entry of the [design library](design-library.md), ready or
proposed, or comes with a new proposed design: a name, a description and a brief.
Either way the file holds the entry's id in its `## Design` section.

For the director a reference to a ready design is a preference. A proposed one is
the design of the serial's vision
([design-job.md](design-job.md#a-serial-that-waits)).

## Design brief

A brief has `look`, `colours`, `lettering` and `motion` of 1 to 300 characters
each, and up to 5 references, each with an `http` or `https` address of up to 300
characters and a note of up to 200 on what to take from it. The researcher gives
at least 1 reference; yours may have none, with pictures instead.

Ideas saved before the library hold a brief in their file, in place of the
`## Design` section. A made-up example:

```markdown
## Design brief

- Look: Cut paper in flat layers
- Colours: Dusk blue with one warm lamp yellow
- Lettering: Rounded hand-drawn capitals
- Motion: Slow sideways drift, one thing moving at a time
- Reference: https://example.com/paper-theatre (the depth of the layers)
```

**Create design** builds a design from such a brief. The director takes it as a
preference when it chooses among the available designs, and is told not to open
the addresses.

## Checks

The researcher returns at most 10 ideas, each with an inspiration and why now
(1 to 600 characters), 1 to 5 trend names, and exactly one of a design id and a
new design. It returns at most 10 proposed designs without an idea, each with the
trends it was seen in. A result with an entry that breaks this is refused as a whole and
researched once more.

Code then checks the ideas in the order returned, against the trends as the
analysis leaves them. An idea is left out when:

- a linked trend does not exist, is archived or is not rising or peak;
- it names a design that is not in the library or is archived;
- its new design's name is in use, archived entries included, or the limit of
  waiting proposed designs is reached;
- it is too close to an earlier idea;
- the limit is reached.

A new design is saved only with its idea. A proposed design without an idea is
left out under the same rules for its trends, name and limit. The other ideas,
designs and trend changes are saved. The log names the reason, never
the idea's text.

## Too close

The significant words of a text are its distinct words of 4 or more characters,
whatever their case and punctuation. A new idea's inspiration is compared with
the whole text of each earlier idea. It is too close when the two texts are equal
apart from case, spacing and punctuation, or when they share at least 3
significant words and these are at least 60% of the smaller of the two sets.

Earlier means every idea with a row, the owner's and the researcher's, waiting,
started or dropped, and the ideas already kept from the same result. One whose
file is missing or unreadable is skipped. The rule misses paraphrases, so the
researcher also reads its own earlier ideas.

## The limit

`MAX_WAITING_RESEARCHER_IDEAS` (default 5, a whole number above 0) is the most
ideas of the researcher that wait at once. One waits while it is in the inbox, or
started with its serial still at the vision. The owner's ideas never count.
Lowering the setting removes nothing; it only stops new ideas.

`MAX_PROPOSED_DESIGNS` (default 20, a whole number above 0) is the most proposed
designs of the researcher that wait at once: those still `proposed`. Yours never
count.

## On the production line

A researcher's idea goes through the same safety check, vision and approval as
the owner's. Until the owner approves the vision, the checker and the director
only read their working folder, with no web, shell or writing
([adr/0016](adr/0016-ideas-are-saved-with-the-analysis-and-a-failing-one-is-left-out.md)). Among new visions, the owner's ideas go first, then the oldest.
Ideas already saved stay when their trend fades.
