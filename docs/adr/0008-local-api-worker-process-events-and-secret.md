# The local API: a worker process, polled events and an owner secret

The pipeline worker is a child process of `serve`, not a thread in it. A run of
the pipeline cannot be cancelled, and its media steps wait for their threads, so
only ending the process stops it at once. The pipeline is already built to resume
a step that was cut off. The process and everything it started are killed
together.

Live updates are server-sent events, driven by one poller that compares a hash of
every row's id and `xmin` with the last one. Events only go to the client, so
WebSockets give nothing more. Polling sees what any process wrote, the Telegram
bot included, and needs no trigger or migration; `LISTEN/NOTIFY` would need both.
Counts and `updated_at` would miss changes. One poll every 2 seconds is light for
one person and a local database. The poller also compares the size and
modification time of `agent-runs.jsonl` and `voice/usage.jsonl`, because real
runs write their use there and not to the database.

Writes need a secret that the owner keeps in `.env`. The decision service does
not check who answers, and listening on loopback does not say who asks: any
program on this PC can, and a browser can be made to by a foreign page. Headers
that the browser sets keep foreign pages out, and the secret, which no browser
sends by itself, keeps out the rest. It is not a sign-in: whoever can read `.env`
can use it, a role with a shell included.
