# Episode files

The files of a rendered episode that `content-factory check-video` reads and
writes. The steps that produce an episode must follow them.

All paths are relative to the episode folder
(`DATA_DIR/serials/<slug>/episodes/ep-NN/`). All times are seconds from the
start of the video.

## Inputs

| File | Content |
|---|---|
| `out/episode.mp4` | The rendered video: MP4, 1080x1920, 30 fps, H.264 and AAC |
| `public/voice.mp3` | The voice track, MP3 |
| `public/words.json` | The spoken words with their timings |
| `public/captions.json` | The caption cues |
| `public/shots.json` | The shot timings |

The JSON files are UTF-8, each with an array of objects at the top level. Every
field shown is required, times are finite numbers with `0 <= start <= end`, and
extra fields are ignored.

`words.json`, one entry per spoken word. It must not be empty.

```json
[{"word": "Hello,", "start": 0.2, "end": 0.6, "line": 1, "speaker": "narrator"}]
```

`captions.json`, one entry per caption cue. An empty array is valid, and leaves
every word uncovered. The `text` of a cue holds the spoken words, also when the
picture shows a digit instead.

```json
[{"start": 0.0, "end": 1.4, "text": "Hello, brave"}]
```

`shots.json`, one entry per shot, in order. It must not be empty.

```json
[{"id": "s1", "start": 0.0, "end": 1.5}]
```

A word is covered when a cue that overlaps it in time (touching counts) contains
the same word, ignoring case and punctuation. Each occurrence in a cue covers one
word.

## Output

The command writes only inside `out/check/`. Each run first removes the reports
and frames of the previous one.

| File | Content |
|---|---|
| `out/check/report.txt` | The readable report, as printed |
| `out/check/report.json` | The same results for programs |
| `out/check/frames/shot-<NN>-<1..3>.jpg` | Full-resolution frames at 10 %, 50 % and 90 % of each shot |

`<NN>` is the shot's position in `shots.json`, starting at 01. File names never
use the shot's `id`.

`report.json`:

```json
{
  "passed": false,
  "checks": [
    {
      "id": "frozen_picture",
      "status": "fail",
      "measured": 2.5,
      "expected": "no frozen stretch over 2.0 s (noise tolerance -60 dB)",
      "at": [{"start": 1.0, "end": 3.5}],
      "message": "The picture does not change."
    }
  ],
  "frames": [{"shot": "s1", "time": 0.15, "path": "out/check/frames/shot-01-1.jpg"}]
}
```

`status` is `pass`, `fail` or `not_verified`. `measured` is a number, a string or
`null`. `at` is empty when no timestamp applies.

The checks are always all listed, in this order:

| Id | Passes when | `measured` |
|---|---|---|
| `resolution` | The video is 1080x1920 | Size |
| `frame_rate` | The average frame rate is 30 fps, within 0.01 | fps |
| `video_codec` | The video codec is H.264 | Codec |
| `audio_codec` | The audio codec is AAC | Codec |
| `length` | The video differs from the voice track by at most 10 % of the voice track | Video length, s |
| `speech_end` | Video and audio last until the last word ends, within 0.05 s | Where the first of them stops, s |
| `loudness` | Integrated loudness is -14 LUFS, within 1 LU | LUFS, `null` for silence |
| `clipping` | True peak is at most 0.0 dBTP | dBTP, `null` for digital silence |
| `blank_frames` | No frame is a single flat colour | Blank frames |
| `frozen_picture` | No stretch over 2.0 s without visible change | Longest stretch, s |
| `caption_coverage` | Every word is covered by a cue | Uncovered words |
| `burned_in_captions` | Never: it is always `not_verified`, and a person must look | `null` |
| `sample_frames` | All sample frames of every shot were extracted | Frames |

`passed` is true, and the command exits 0, when no check is `fail`. It exits 1
when a check fails or when it could not run; then there is no `report.json`.
