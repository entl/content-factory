# Telegram bot

`content-factory telegram-bot` sends you every open decision with its material,
takes your answers, and asks you to confirm published drafts.

## Set it up

1. In Telegram, open a chat with `@BotFather`, send `/newbot` and follow the
   questions. It gives you a token of the form `<digits>:<letters and digits>`.
   Set it as `TELEGRAM_BOT_TOKEN` in `.env`. Keep it secret: whoever has it
   controls the bot.
2. Find your own numeric user id, for example by sending a message to
   `@userinfobot`, and set it as `TELEGRAM_OWNER_ID`. It is a number, not your
   user name.
3. Open your new bot and press **Start**. A bot cannot write to you first.
4. The database must be running and migrated, and `DATA_DIR` set (see
   [AGENTS.md](../AGENTS.md)).

## Run it

`uv run content-factory serve` runs the bot beside the factory
([api.md](api.md)). To run the bot alone:

```
uv run content-factory telegram-bot
```

It cannot run beside `serve` on one `DATA_DIR`: only one bot runs on it.

It runs until you press Ctrl+C. While it is off nothing is lost: at the next
start it sends what is still open. Telegram keeps your taps and replies for 24
hours, so give the bot a run within that time, or answer again.

Without `TELEGRAM_BOT_TOKEN` the command says that the bot is off and ends. Only
one bot runs on a `DATA_DIR` at a time.

## What you get

For each open decision: the material first, then a message with the kind, the
subject, the serial and episode, the reason and three buttons.

- **Approve** and **Reject** save your answer at once.
- **Request changes** asks for the changes. Reply to that message with text. A
  text reply to any message of a decision does the same, without the button.
- Other text changes nothing, and the bot tells you to reply to a decision
  message.

A decision that is still open 24 hours after it was last sent is sent again, with
its material. A decision that was answered, here or in the UI, loses its buttons
and shows what was decided and where.

Each draft that is not yet confirmed as published gets one message with a
**Published** button. Tap it after you publish the draft on that platform. It is
not repeated.

When a serial starts to [wait for its design](design-job.md#a-serial-that-waits),
you get one message without buttons that names both. It is not repeated, and not
sent when the wait is over before the bot could send it.

The bot reacts only to your account, in your private chat with it. Everyone else
is ignored without a reply.

## Material

| File type | Sent as |
|---|---|
| `.md`, `.txt` | messages, each starting with the path; a document when more than 3 are needed |
| `.jpg`, `.jpeg`, `.png`, `.webp` | photos; a document when over 10 MB or refused as a photo |
| `.mp4` | video |

- A file of 50,000,000 bytes or more is never sent. Nothing is compressed or
  resized.
- From a folder and its subfolders: at most 2 texts, 6 images and 1 video,
  nearest to the top first, then by name. Links, `node_modules` and names that
  start with a dot are skipped, and no more than 5,000 entries are looked at.
- Only files inside `DATA_DIR` are read.

The message with the buttons names what was not sent and why: missing,
unsupported (also a text file that is not UTF-8), 50 MB or more, outside
`DATA_DIR`, could not be read, upload failed, or nothing to show for an empty
folder. At most 10 paths are listed. It also says when not everything in a
folder was sent.

## Errors

The command ends with one `error:` line when:

| Message | What to do |
|---|---|
| `missing settings: ...` | Set the named variables in `.env` |
| `TELEGRAM_OWNER_ID must be a positive integer` | Use your numeric id |
| `TELEGRAM_BOT_TOKEN must be <digits>:...` | Copy the whole token from BotFather |
| `cannot connect: ...` or `the database is not migrated` | Start the database, or run `migrate` |
| `another Telegram bot is running on this DATA_DIR` | Stop the other one |
| `Telegram refused TELEGRAM_BOT_TOKEN` | The token is wrong or was revoked; get it from BotFather |

While it runs, the bot logs these and goes on:

| Log message | Meaning |
|---|---|
| `Lost the connection to Telegram` | No network or a Telegram fault. It retries, at most 30 seconds apart, and says `Working again` |
| `Another program or a webhook is using this bot` | Stop the other program, or remove the webhook |
| `The owner must open the bot and press Start` | Telegram refused a message to you. Press Start; it is tried again after 5 minutes |
| `Database error` | The database is down or failing. No answer is lost |
| `Telegram: ... HTTP 429, waiting` | Too many messages; it waits as long as Telegram asks |
| `Sending failed: ...`, `Skipped an update: ...` | An unexpected error on one item; the rest goes on |

The logs name only the kind of error. They never hold the token, an address or
the text of a message.
