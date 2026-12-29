"""The pipeline worker on the fakes, as `serve` would run the real one.

`python fake_worker.py <folder>`, with `<folder>/data` as its `DATA_DIR`. While
`<folder>/hang` exists, the vision step starts a program that does not end and
waits for it, as a role's run would. While `<folder>/escalate` exists, the safety
check fails, which asks the owner about the idea's text.

To try it behind the API, with a migrated database and the web UI built, use a
new folder and set in the environment `DATA_DIR` to `<folder>/data` (as an
absolute path), `DATABASE_URL` and `API_OWNER_SECRET`. Then, from the repository:

    uv run python tests/serve_fake.py <port> tests/fake_worker.py <folder>

A new idea waits while a serial is in production, so to see the escalation make
`<folder>/escalate` before adding the first idea: answering it with approve then
leads to the vision's approval.
"""

import math
import os
import subprocess
import sys
import threading
from pathlib import Path

from pipeline_fakes import Factory

from content_factory import process_tree
from content_factory.pipeline.ports import SafetyResult
from content_factory.pipeline.worker import work
from content_factory.settings import DATABASE_URL, load_settings

_STEP = (
    "import os,time;from pathlib import Path;"
    "Path('step.tmp').write_text(str(os.getpid()));"
    "os.replace('step.tmp','step.pid');time.sleep(120)"
)


def main(folder: Path) -> None:
    factory = Factory(load_settings(DATABASE_URL)[DATABASE_URL], folder)

    def hook(event: str, episode: str) -> None:
        if event == "start:safety" and (folder / "escalate").exists():
            refusal = SafetyResult(False, "The fake safety check found a problem.")
            factory.world.answers["safety"] = [refusal]
        if event == "start:vision" and (folder / "hang").exists():
            process_tree.run(
                [sys.executable, "-c", _STEP],
                cwd=folder,
                env=os.environ,
                stdin=subprocess.DEVNULL,
                stdout=sys.stdout.buffer,
                stderr=sys.stderr.buffer,
                deadline=math.inf,
            )

    factory.world.hook = hook
    (folder / "worker.pid").write_text(str(os.getpid()))
    work(factory.pipeline(), threading.Event(), pause=0.2)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
