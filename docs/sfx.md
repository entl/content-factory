# Sound effects and music

The pipeline's SFX step gives every `SFX` and `MUSIC` row of `lines.json` a
sound file. It runs in the pipeline worker of `serve` ([api.md](api.md)).

The sound producer only plans, one entry per cue: a library file, a file it made
with code inside the episode folder, or, only when neither is possible, a request
to find one (a search query, a prompt and a length of 0.5 to 30 seconds). Code
does the rest. The agent downloads and buys nothing, never writes to the library
and is given no key.

A valid plan is saved in the episode's `run/sfx-plan.json` for its
`lines_timed.json` and feedback, so running the step again asks no agent and
cannot buy a second sound through a changed prompt. A new plan is made when a
file it names is gone or unusable.

A run that follows the owner's approval of a purchase uses the plan the asked-about
request came from, also when the feedback has changed since, for example through
instructions for the animation. If a local file is gone by then, new entries
replace only those that had no prompt.

## Sources, in order

1. The library, `DATA_DIR/sfx`: a regular file directly in it, not a link.
2. A file made with code inside the episode folder, without links.
3. [Freesound](https://freesound.org), CC0 only, when `FREESOUND_API_KEY` is set.
4. ElevenLabs sound effects (`eleven_text_to_sound_v3`).

All cues are searched for free before anything is bought. There is no Mixkit
download: add such sounds to the library by hand.

From Freesound, code asks only for the ID, licence, length and preview address,
and takes the first CC0 result whose length is between the requested one and the
larger of 10 seconds and 4 times that. It downloads the MP3 preview over HTTPS
from `freesound.org` or a subdomain, without following redirects and without the
key. No suitable result moves on to ElevenLabs. A network error, a refused key or
a bad response fails the step instead, so a fault in a free source never leads to
spending.

## Limits and purchases

A sound reserves `max(200, ceil(80 x seconds))` credits, twice the documented
price, and counts the reserve or the reported cost, whichever is larger. Before
the first purchase, all sounds still to buy must fit both
`SFX_MAX_CREDITS_PER_EPISODE` (every sound request of the episode in the ledger,
from all rounds) and what is left of `ELEVENLABS_MONTHLY_CREDITS` (voice and
sounds together). Both are checked again before each request.

Each request is written to the [voice ledger](voice.md#ledger) before it is sent,
and the response is saved as `DATA_DIR/voice/<key>.mp3` before it is checked. The
key covers every request field that changes the audio, so the same sound is
bought once for all rows and episodes. A request that may have been paid and has
no usable saved response is put to the owner by its request ID and sent again
only with that approval.

## Library files

Every sound is checked with ffprobe: `.mp3` or `.wav`, the matching format, an
audio stream, a length above 0 and at most 20 MB.

New sounds are named `code-<hash>`, `freesound-<id>` or `elevenlabs-<hash>`, and
beside each is `<file name>.json`, written first:

| Field | Content |
|---|---|
| `source` | `code`, `freesound` or `elevenlabs` |
| `licence` | `own`, `CC0` or `elevenlabs` |
| `labels` | `["elevenlabs"]` for bought sounds, otherwise empty |
| `description` | the cue's own text |
| `url` | Freesound only, built from the ID |

An existing sound is never overwritten: the same content is reused, and other
content under the same name fails the step.

## `sfx_cues.json`

Each cue's sound is copied to the episode's `public/sfx/`, then the list is
written, only when every cue has a file:

```json
[{"row": 2, "file": "public/sfx/freesound-123.mp3", "source": "freesound"}]
```

`source` is `library`, `code`, `freesound` or `elevenlabs`.

## Not yet confirmed by a real request

No request has been made to ElevenLabs or Freesound. Check with the first real
ones:

- the price of a sound (the documentation says 40 credits per second when the
  length is set), and whether the response reports a cost in any header;
- that `eleven_text_to_sound_v3` is accepted by `/v1/sound-generation`;
- the Freesound filter `license:"Creative Commons 0"` and what the `license`
  value of a result looks like;
- that a preview downloads without the token.
