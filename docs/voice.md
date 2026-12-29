# Voice track and word timings

```
uv run content-factory voice <serial> <episode> [--resend]
```

The command turns `lines.json` of one episode into a voice track with word
timings, using the ElevenLabs text-to-speech API. It works on
`DATA_DIR/serials/<serial>/episodes/<episode>/`. `<serial>` is lowercase
letters, digits and hyphens, starting with a letter or digit. `<episode>` is
`ep-` and two or more digits.

It needs `DATA_DIR`, `ELEVENLABS_API_KEY`, `ELEVENLABS_MONTHLY_CREDITS` and
`VOICE_MAX_CREDITS_PER_TAKE`.

## Input: `lines.json`

UTF-8, in the episode folder:

```json
{
  "voices": {"Narrator": "<voice id>", "Mira": "<voice id>"},
  "rows": [
    {"type": "MUSIC", "text": "slow piano"},
    {"type": "VO", "speaker": "Narrator", "text": "The door was open."},
    {"type": "SFX", "text": "door creaks"},
    {"type": "LINE", "speaker": "Mira", "text": "Hello?"}
  ]
}
```

- `VO` and `LINE` rows are spoken. Only their text is sent to ElevenLabs.
- `SFX` and `MUSIC` rows only get a cue time.
- Every row needs a `text` that is not blank. A spoken row also needs a
  `speaker` with a voice ID (ASCII letters and digits) in `voices`, and a text
  of at most 100,000 characters with something to say outside audio tags.
- At least one row is spoken. Extra keys are ignored.

All of this is checked before any request.

## Voice list

`DATA_DIR/voices.json` lists the voices the pipeline may use, by name:

```json
{"<name>": {"id": "<voice ID>", "description": "<optional>"}}
```

Names are unique and not blank, and an ID is ASCII letters and digits. The
director chooses names from it under `## Voices` in the vision, and the script
must give each speaker that voice and use no other. The pipeline checks this
again before every purchase. The `voice` command does not read the list.

A retake in the pipeline changes only audio tags and punctuation. The approved
lines are kept in the episode's `run/approved-lines.json`; a `lines.json` whose
speakers, voices or words differ from it gets no retake.

## Audio tags

Text in square brackets directs the delivery, for example `[whispers]`,
`[sighs]` or `[low, quiet voice]` (see ElevenLabs' guide to prompting Eleven
v4). The tags are sent with the text and are never words: any `[...]` is left
out of `words.json` and of a row's `start` and `end`. So a row that ends in
`[laughs]` ends, for its timings and the next cue, at its last word. The `text`
in `lines_timed.json` keeps the tags. Write square brackets for tags only.

Pauses come from tags, ellipses and punctuation; Eleven v4 does not support
SSML. IPA between slashes, such as `/kimono/`, is a pronunciation, but it
appears in `words.json` as written.

## Output

The files go to the episode's `public/`. They are written only when every
spoken row is available, so a failed run leaves earlier files as they were.
Times are seconds from the start of `voice.mp3`, rounded to 3 decimals.

**`voice.mp3`**: all spoken rows in order, joined frame by frame without
re-encoding and with no added silence. Every row must have the same sample rate
and channel mode.

**`words.json`**: the words in spoken order, as `check-video` reads them
([episode-files.md](episode-files.md)). A word is a run of characters
without whitespace, punctuation included. `line` is the row's index in `rows`,
counted from 0.

```json
[{"word": "The", "start": 0.0, "end": 0.12, "line": 1, "speaker": "Narrator"}]
```

**`lines_timed.json`**: one item per input row, in order.

```json
[
  {"line": 0, "type": "MUSIC", "text": "slow piano", "cue": 0.0},
  {"line": 1, "type": "VO", "speaker": "Narrator", "text": "The door was open.",
   "start": 0.0, "end": 1.21},
  {"line": 2, "type": "SFX", "text": "door creaks", "cue": 1.21}
]
```

A spoken row runs from the start of its first word to the end of its last one.
A `cue` is the `end` of the nearest spoken row before it, or 0 if there is none.

## Saved responses

Each spoken row is one request, sent one at a time with the model
`eleven_v4` to `/v1/text-to-speech/{voice_id}/with-timestamps`. Only `text` and
`model_id` are sent, so each voice's stored settings apply (Eleven v4 has
Stability and Similarity, and no Style or Speed). Every successful response is
saved as received in `DATA_DIR/voice/<key>.json`, where the key is a SHA-256 of
the text, voice ID and model. A row with a usable saved response is never bought
again, in any episode. When every row is saved, the command makes no request,
checks no limit and rebuilds the three files.

Nothing is retried automatically. The first failed request stops the run.

Sound effects bought by the pipeline ([sfx.md](sfx.md)) are saved in the same
folder as `<key>.mp3`, as received.

## Credit limits

A row is estimated at one credit per character, tags included. The number of
credits ElevenLabs takes per character depends on the plan, so this may be off;
the reported cost is what gets recorded and checked. Before the first request, and
again before each later one, the command refuses if

- the take (recorded credits for saved rows, the estimate for the rest) is more
  than `VOICE_MAX_CREDITS_PER_TAKE`, or
- the rows still to buy are estimated at more than what is left this month:
  `ELEVENLABS_MONTHLY_CREDITS` minus the credits in the ledger for the current
  calendar month, UTC.

Only requests in the ledger are counted. **Credits spent elsewhere on the same
ElevenLabs account are not counted**, and the account's balance is not checked.

## Ledger

`DATA_DIR/voice/usage.jsonl` is only appended to. Each request has an entry
written to disk before it is sent (`id`, `time`, `key`, `estimate`) and one
with its result (`id`, `outcome`, `credits`, and `estimated: true` when the
estimate stands in for a missing cost).

A sound effect is recorded in the same ledger, with its `episode`
(`<slug>/ep-NN`), under the same lock. It counts towards the same month, and its
reserved price is described in [sfx.md](sfx.md).

| What happened | `outcome` | `credits` |
|---|---|---|
| Success, full response | `bought` | the reported cost, or the estimate |
| Could not connect | `not sent` | 0 |
| 4xx other than 408 | `rejected` | the reported cost, or 0 |
| Anything else after connecting: timeout, dropped connection, partial response, 408, 3xx, 5xx | `unknown` | the reported cost, or the estimate |

A request with no result entry, for example after a crash, is `unknown` and
counts at its estimate.

If any line cannot be read, the command spends nothing and names the file and
line. Repair that line by hand; deleting the ledger would forget what was spent.

Only one `voice` run at a time may use a `DATA_DIR`.

### Copy into the database

`uv run content-factory import-voice-usage` copies the ledger's requests into the
database's usage records and leaves the file as it is. It needs `DATABASE_URL`
and `DATA_DIR`, and can be run again at any time: it adds new requests and fills
in outcomes recorded since. `voice` needs no database and still counts the month's
credits from the ledger only.

## Not yet confirmed by a real request

No request has been made to ElevenLabs. Its documentation shows `eleven_v4` on
the text-to-speech endpoint, but its model list names only Text to Dialogue,
and it says nothing of audio tags in the timestamps or of the credits per
character. Make the first take one short row with a tag and a low
`VOICE_MAX_CREDITS_PER_TAKE`, then check that:

- the request is accepted (a refused one is not charged);
- `voice.mp3` plays, and the tag is neither spoken nor in `words.json`;
- the word times match the audio;
- the last line of `usage.jsonl` has no `"estimated": true`, and its `credits`
  match what ElevenLabs shows.

## Estimate without buying

[`measure-episode`](measure-episode.md) asks what a take would buy before it
buys: the rows without a saved response, their estimate and the unresolved ones.
It uses the same logic as this command and sends nothing.

## `--resend`

A row is unresolved when it was bought, or may have been, but no usable saved
response exists. The command then stops before any request and names the rows.
`--resend` sends them again, which may charge them a second time. It never buys
a row that has a usable saved response, and both credit limits still apply.
