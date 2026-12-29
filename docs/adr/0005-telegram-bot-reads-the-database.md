# The Telegram bot reads the database and is not a Notifier

The bot polls the database for open decisions and records every message it sends
in `telegram_messages`, instead of being one of the `Notifier`s of
`DecisionService`. Decisions are opened by other processes, and notifiers hear
only of their own process. `decisions.asked_at` is one value for all notifiers,
so it cannot say whether Telegram was reached. The record of sent messages
drives the 24-hour repeat, shows answered decisions as decided, and lets a reply
be matched after a restart.

## Considered Options

- **A Telegram `Notifier`**: rejected because it misses decisions opened by
  another process or while the bot is off, and a decision another notifier
  delivered would not reach Telegram for 24 hours.
- **A delivery column on `decisions`**: rejected because one decision has
  several messages, and replies and edits need each message's id.

## Consequences

A decision reaches Telegram within one polling round, about 10 seconds. The bot
keeps its own 24-hour clock, so `repeat()` and `asked_at` do not affect it.
