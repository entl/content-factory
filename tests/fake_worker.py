"""The pipeline worker on the fakes, as `serve` would run the real one.

`python fake_worker.py <folder>`. While `<folder>/hang` exists, the vision step
starts a program that does not end and waits for it, as a role's run would.
While `<folder>/plan-limit` exists, every agent step reaches the plan limit: it
waits `PLAN_LIMIT_SECONDS` and is tried again.

The worker writes the records that real runs write: a line in `agent-runs.jsonl`
for each agent step, and a ledger entry for each voice it buys. To see them on
the web UI's Usage page, after `npm run build`, with a migrated database in
`DATABASE_URL` and `<folder>` outside the repository:

1. Set `DATA_DIR` to `<folder>/data`, the folder this worker writes to,
   `API_OWNER_SECRET`, and `ELEVENLABS_MONTHLY_CREDITS` to a made-up number.
2. `python tests/serve_fake.py <port> tests/fake_worker.py <folder>`
3. Open `http://127.0.0.1:<port>/usage`, which shows the disk space at once, and
   add an idea on `/inbox` in a second tab. Runs appear.
4. The voice is bought once the vision is approved. `GET /api/decisions` gives
   its ID; `POST /api/decisions/<id>/answer` with `{"answer": "approve"}` and
   `Authorization: Bearer <API_OWNER_SECRET>` approves it. Credits appear.
5. For a plan wait, create `<folder>/plan-limit` before step 3 or 4, and delete
   it to let the pipeline go on.
"""

import json
import math
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

from pipeline_fakes import Factory

from content_factory import process_tree
from content_factory.agent_run import RECORDS_FILE
from content_factory.elevenlabs import BOUGHT
from content_factory.ledger import LEDGER_FILE, LEDGER_FOLDER, Ledger
from content_factory.pipeline.worker import work
from content_factory.production.ports import PlanReached
from content_factory.settings import DATABASE_URL, load_settings

_STEP = (
    "import os,time;from pathlib import Path;"
    "Path('step.tmp').write_text(str(os.getpid()));"
    "os.replace('step.tmp','step.pid');time.sleep(120)"
)

PLAN_LIMIT_SECONDS = 5
# The role that would do each step the fake roles play.
_ROLES = {
    "safety": "safety-checker",
    "vision": "director",
    "write": "script-writer",
    "review_script": "director",
    "judge_take": "director",
    "revise_lines": "sound-producer",
    "animate": "animator",
    "post": "post-producer",
    "review_video": "director",
}
_VOICE_CREDITS = 120


def _record_run(data_dir: Path, role: str, outcome: str) -> None:
    usage = {
        "input_tokens": 40,
        "cache_creation_input_tokens": 300,
        "cache_read_input_tokens": 2000,
        "output_tokens": 500,
    }
    record = {
        "started_at": datetime.now(UTC).isoformat(),
        "run": None,
        "role": role,
        "attempt": 1,
        "model": "fake-model",
        "duration_seconds": 1.5,
        "usage": usage if outcome == "success" else None,
        "model_usage": None,
        "outcome": outcome,
    }
    with (data_dir / RECORDS_FILE).open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(record) + "\n")


def _record_purchase(data_dir: Path, episode: str) -> None:
    (data_dir / LEDGER_FOLDER).mkdir(exist_ok=True)
    ledger = Ledger(data_dir / LEDGER_FOLDER / LEDGER_FILE)
    number = ledger.start(episode, _VOICE_CREDITS)
    ledger.finish(number, BOUGHT, _VOICE_CREDITS, estimated=False)


def main(folder: Path) -> None:
    factory = Factory(load_settings(DATABASE_URL)[DATABASE_URL], folder)

    def hook(event: str, episode: str) -> None:
        moment, step = event.split(":")
        role = _ROLES.get(step)
        if role is not None and moment == "start" and (folder / "plan-limit").exists():
            _record_run(factory.data_dir, role, "plan_limit")
            resets_at = datetime.now(UTC) + timedelta(seconds=PLAN_LIMIT_SECONDS)
            raise PlanReached("the fake plan is used up", resets_at, None)
        if role is not None and moment == "end":
            _record_run(factory.data_dir, role, "success")
        if event == "sent:voice":
            _record_purchase(factory.data_dir, episode)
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
    # The waits have to end, and the API compares them with the present.
    pipeline = factory.pipeline(clock=partial(datetime.now, UTC))
    work(pipeline, threading.Event(), pause=0.2)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
