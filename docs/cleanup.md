# Cleanup after publication

Seven days after an episode was published, the factory deletes its intermediate
files: leftover renders, check results and render logs. The final video and
everything needed to make it again stay. A backup does not bring a deleted file
back, because backups leave rendered media out.

## When it runs

While `serve` runs, with `--api-only` too: once soon after it starts, then every
24 hours. After a run that failed as a whole, for example because the database
could not be reached, it tries again after 1 hour. A failure is written to the
log and does not stop `serve`. When `serve` stops, the cleanup stops between
two files, and a later run deletes the rest.

## Which episodes

An episode is cleaned only when all of these hold:

- its status is `published`;
- it has at least one publication, and each of them is confirmed as published;
- the latest confirmation is at least 7 x 24 hours old.

A due episode is left alone, with a reason, when:

- its folder does not exist, its serial's slug is not a plain folder name, or
  more than one episode in the database leads to the folder;
- `out/episode.mp4` is missing, empty or not a regular file;
- `serials`, the serial's folder, `episodes`, the episode's folder or `out` is a
  link;
- another process holds the serial's lock, `serials/.<slug>.lock`, as a
  `measure-episode` run does; a later run cleans it;
- `cleanup.jsonl` cannot be written, or is a link.

## What is deleted

Only regular files with these names, each only in the folder shown, relative to
the episode's folder:

| File | What it is |
|---|---|
| `out/silent-<run id>.mp4` | A silent render left by an interrupted render |
| `out/final-<run id>.mp4` | A final render left by an interrupted render |
| `out/render-<12 hex>.mp4` | The same, from `measure-episode` |
| `out/check/report.json` | The video check's results |
| `out/check/report.txt` | The same, readable |
| `out/check/frames/shot-NN-K.jpg` | The check's sample frames |
| `run/silent-<run id>.log` | A silent render's log |
| `run/final-<run id>.log` | A final render's log |
| `run/render-<12 hex>.log` | A `measure-episode` render's log |

`<run id>` is a whole number from 1, `<12 hex>` is 12 characters of `0-9a-f`.

## What is kept

Everything else, including files the factory does not know: `out/episode.mp4`,
the script, lines, post text, bible section, cues, `src/` and `public/`, the
other files in `run/`, temporary files, and whatever a design's own render
command leaves. Folders stay, also empty ones. Nothing outside the episode's
folder is deleted: not designs, serial assets, the sound library, saved voice
responses, ledgers or backups. No link below `DATA_DIR` is followed or deleted.

## See what would be deleted

```
uv run content-factory cleanup-preview
```

It needs `DATA_DIR` and `DATABASE_URL` and changes nothing. For each due episode
with something to delete it prints the serial, the episode, when it was
confirmed (UTC) and every file, relative to `DATA_DIR`, with its size; then the
episodes left alone with the reason, and the number and total size of the files.
It does not look at locks, so a real run may skip an episode that is in use.

## The record

`DATA_DIR/cleanup.jsonl` gets one JSON object per line and is never trimmed. It
is not in backups. Paths are relative to `DATA_DIR`, sizes in bytes, times in
UTC.

Before the first deletion in an episode:

```json
{"event": "started", "time": "2030-01-09T10:00:00+00:00", "slug": "fox", "episode": "ep-01", "files": [{"path": "serials/fox/episodes/ep-01/out/check/report.txt", "size": 812}]}
```

After the last one, also when the run was stopped:

```json
{"event": "finished", "time": "2030-01-09T10:00:00+00:00", "slug": "fox", "episode": "ep-01", "deleted": [], "failed": [{"path": "serials/fox/episodes/ep-01/out/check/report.txt", "reason": "Permission denied"}]}
```

A file that could not be deleted is tried again by the next run. A `started`
line without a `finished` line means that the run was interrupted, so some of the
listed files may be gone. An episode with nothing to delete adds no lines.
