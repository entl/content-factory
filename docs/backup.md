# Backup and restore

One backup is one zip file that holds the factory's files and database. `serve`
takes one every day, and you can take one by hand.

## Set it up

Make a folder, on another drive if you can, and name it in `.env`:

```
BACKUP_DIR=E:\factory backups
```

- It is an absolute path. It is not the repository, the main checkout or
  `DATA_DIR`, is not inside one of them and does not contain one.
- The factory never creates it. While it does not exist, for example with the
  drive unplugged, backups fail instead of filling a folder on the local disk.
- A backup holds private content and is **not encrypted**. On Windows, who can
  read it is set by the folder, so choose one that only you can read.
- **Restore only backups you trust.** A design can name programs to run.

## Take one

```
uv run content-factory backup
```

It needs `DATA_DIR`, `DATABASE_URL` and `BACKUP_DIR`, prints the backup's path
and size and what it skipped, and may run while the factory works. A file is
named `content-factory-backup-<UTC time>.zip` only after every entry has been
read back and checked. One backup, restore or removal runs at a time.

## The daily backup

While `serve` runs, it checks about once a minute and takes a backup when the
newest good one is more than 24 hours old or there is none. After a failure it
tries again about an hour later. A good backup dated in the future does not count.

A notice goes to you on Telegram when a backup fails, in `serve` or in the
`backup` command, and when `serve` runs without `BACKUP_DIR`. It repeats at most
once in 24 hours while there is no good backup, and gives the time of the last
one. Without `TELEGRAM_BOT_TOKEN` and `TELEGRAM_OWNER_ID`, and with
`serve --api-only`, `serve` writes it to its log. The time of the last notice is
in `DATA_DIR/backup-notice.json`.

**While `serve` is not running, no backup is taken and no notice is sent.** A
backup that hangs, for example on a dead network drive, is not noticed either.

## Old backups

After each good backup, all but the 14 newest good ones are deleted; the new one
is always kept. A good backup is a file with a backup's name whose every entry is
as its manifest lists it. Damaged backups and other files are never deleted and
do not count towards the 14. A partial file left by a crash is deleted by the
next backup.

## What is in it

- `memory/`, `designs/`, `design-jobs/`, `design-pictures/`, `serials/`,
  `policy/`, `voices.json` and `voice/usage.jsonl` (up to its last complete line)
- every table of the database, read at one moment before the files

## What is left out

- `.env` and other secrets: `.env`, `.env.*` (except `.env.example`), `.npmrc`,
  `.netrc`, `*.pem` and `*.key`, in any letter case. **Keep them somewhere else.**
- video and audio under `serials/`: `.mp4`, `.m4v`, `.mov`, `.webm`, `.mkv`,
  `.avi`, `.mpg`, `.mpeg`, `.wmv`, `.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`,
  `.oga`, `.opus`, `.flac`, `.aif`, `.aiff` and `.wma`
- the saved voice responses in `voice/`, the sound library `sfx/` and
  `agent-runs.jsonl`
- the collected trend data in `collected/` ([collection.md](collection.md))
- installed or generated folders inside a design, design job or serial: `node_modules`,
  `.git`, `out`, `dist`, `build`, `.cache` and `__pycache__`
- lock files, temporary files, and anything reached through a link or junction.
  If one of the folders or files under "What is in it" is itself a link, the
  backup fails.

So after a restore, lost audio may have to be bought again, and lost videos
rendered again.

## Restore

Stop `serve`, the Telegram bot and every other command first.

On a new machine:

1. Set up the repository ([AGENTS.md](../AGENTS.md#setup)) and start the
   database.
2. Put your saved `.env` back, and set `DATA_DIR`, `DATABASE_URL` and
   `BACKUP_DIR` in it.
3. `uv run content-factory restore --list` shows the good backups.
4. `uv run content-factory restore` restores the newest one, or
   `uv run content-factory restore --from <backup name>` another. An empty
   database need not be migrated, and a folder from `init` counts as empty.

Over existing data:

1. `uv run content-factory backup`, so that you can go back.
2. `uv run content-factory restore --from <backup name> --overwrite`. Name the
   backup: without `--from` it takes the one you just made.

`--overwrite` makes everything a backup covers equal to the backup: newer files
that a backup would hold are deleted, and the database is replaced. Files that
backups leave out are not touched.

Restore checks the whole backup and both targets before it changes anything. If
the newest backup is damaged it says so and stops; name an older one with
`--from`. If it fails after it began to change things, **do not start the
factory**; run the same command with `--overwrite`.

## A restore goes back in time

Spending and drafts after the backup are not in the restored records, so the
spending limits count too little and a draft could be sent again. **Before you
start the factory**, check your usage at ElevenLabs and your drafts at TikTok,
and ignore Telegram messages sent after the backup.
