# The render worker is a component with a file lock

The render worker is code in the process that needs a render, not a service or a
queue. It starts each render as its own process and holds `DATA_DIR/render.lock`
while it runs, so that one render at a time runs on this PC even when the
pipeline and `measure-episode` run side by side. The OS frees the lock when its
holder dies, so nothing has to be cleaned up. Waiting renders have no order, which
is enough for the one or two that can wait.

The command in a design's `render.json` is the only interface to its kit. It says
what to make with `{mode}`, `silent` or `final`, so the code knows nothing of the
kind of kit and has no branch for a design.
