# `serve` runs the bot as a child process and starts only when all is there

`content-factory serve` is the one command of the factory. It runs the Telegram
bot as a child process, the same way as the pipeline worker: stopping and
reporting are the same for both, a crash of the bot cannot stop the API, and the
bot keeps its own wiring and its lock on `DATA_DIR`. A thread would share the
API's process and need a second way to stop it.

Before it starts either child, `serve` checks the settings and services they
need, and refuses to start when one is missing or unreachable, naming all of
them at once. A half-working line would use the Claude plan on work it cannot
finish, and a missing credit limit would let money be spent without one. The
cost is that `serve` does not start while Telegram or Postiz is down. `serve
--api-only` needs none of this, for web development, as it starts no child.

The credit limits that passed the check are handed to the children in their
environment, which wins over `.env`, so the limits shown at the start are the
ones in force until `serve` stops.
