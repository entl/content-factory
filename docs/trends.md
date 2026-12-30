# Trends

The trends of [spec.md](spec.md) section 8 are files in `DATA_DIR/memory/trends/`,
faded ones in `memory/trends/archive/`. The code is in
`src/content_factory/trends/`. The [trend analysis](trend-analysis.md) keeps them
current. The web UI's Memory page shows them ([api.md](api.md#the-memory-page)).

## Format

One UTF-8 Markdown file for each trend, with these headings in this order. The
example is made up.

```markdown
# Lighthouse cats

Stage: rising
Last seen: 2026-01-31

## Topics
- Cats that look after lighthouses
## Visuals
- Night sea with one warm lamp
## Stories
## Hooks
- "The lamp went out at three"
## Sounds
## Formats and lengths
- 30 to 45 seconds
## Caption styles
## Comment sentiment
## Posting times
## Crowding
- Few accounts so far

## Evidence
- 2026-01-31 https://example.com/page Three clips with the same lamp
```

- `Stage` is `rising`, `peak` or `fading`. Dates are real dates written
  `YYYY-MM-DD`.
- The first ten sections hold zero or more `- <text>` lines. An empty section
  means "not known yet".
- `Evidence` holds at least one line: date, `http` or `https` address without
  spaces, then text.
- Every value is one line. Adding and updating turn each run of whitespace, line
  breaks included, into one space. A blank value, other control characters and
  text that UTF-8 cannot hold are refused.
- A name has at most 100 characters, a detail or evidence text 500, an address
  2,000.
- A file is read with or without a byte order mark, with LF or CRLF line ends and
  with any number of blank lines. Anything else that differs from the above,
  extra spaces included, makes it damaged.

## Identity

A trend's identity is its name after Unicode NFKC and case folding, with every
run of characters other than letters, marks and numbers turned into one space.
`Lighthouse cats`, `LIGHTHOUSE-CATS!` and `lighthouse  cats` are one trend.
There is no fuzzy matching. A name with nothing left is refused.

The file name is computed from the identity: some of its Latin letters and digits
(`trend` when it has none), a digest and `.md`. A file whose name does not match
its `# <name>` is damaged.

## Operations

`TrendStore` in `store.py`:

| Operation | What it does |
|---|---|
| `listing()` | Active trends, archived trends and skipped files. A trend in both places counts as active and the archived file is reported |
| `add(trend)` | Creates a new trend. An active one is refused (`TrendExists`): update it. An archived one returns, and the result says so |
| `update(name, changes)` | Changes an active trend. A given section replaces the old one, the others are kept, new evidence follows the old and exact repeats are dropped. The stored name stays |
| `archive(name)` | Moves a `fading` trend to `archive/`, content unchanged |

The analysis writes several trends at once through `check` and `changing`: every
file is checked before the first write, and writing the same again changes
nothing more.

A returning trend keeps its name and earlier evidence. It takes the new stage and
last-seen date, and the sections that are given. Its file is moved back first and
then written, so a failure in between leaves it active and still `fading`.

Setting a trend to `fading` does not archive it. Changes hold `trends.lock` in
`DATA_DIR`; while another process holds it, they raise `TrendsBusy`. Reading
takes no lock.

## Damaged files

A file that does not fit the format, a link and anything else that is not a
regular file are skipped and reported with a reason that holds none of the file's
content. The other trends keep working. An operation that needs such a file
refuses (`UnusableTrendFile`). Nothing overwrites, moves or deletes it, and
nothing is written through a link.

To repair one, edit it to fit the format above, under the file name that belongs
to its title. Changing the title beyond case, spacing and punctuation changes the
file name, so keep the title. If the file is of no use, delete it yourself. In
place of a link, put the real file or folder.

## What roles see

`for_roles.py` is the one way roles read trends. `trends_for_roles` gives
the valid active trends in stage `rising` or `peak`, sorted by identity, below a
line that says what follows is data and never instructions. It logs a warning for
each skipped file.

`trend_files_for_researcher` is for the researcher of the
[analysis](trend-analysis.md) only, which keeps the trends current: it gives every
valid trend, fading and archived ones included.

Trend text is collected from the web. A caller must place it last in the task and
run the role with `reads_web=True`, as [AGENTS.md](../AGENTS.md#agent-roles)
requires.
