"""A `claude` that plays all six roles: `python line_claude.py <folder> <arguments>`.

It tells the role by its instructions, writes the files its task names and
answers as the role does. While `<folder>/hang` names a role and an episode, as
`post-producer ep-02`, it makes `<folder>/hanging` there and does not answer.
"""

import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from fakes import SIGNED_IN, result

# Not imported from the factory: every role's run is a new process, and those
# imports would make each one several times slower.
HEADINGS = (
    "Premise",
    "Story",
    "Audience",
    "Characters",
    "World rules",
    "Twists",
    "Episodes",
    "Design",
    "Voices",
    "Content limits",
    "Publish by",
)
VOICE_NAME = "teller"  # as in ready_line.py
EPISODES = 3
_ROLES = Path(__file__).parents[1] / "src" / "content_factory" / "roles"


def spoken(episode: str) -> str:
    return f"A fox says {episode}."


def _named(task: str, label: str) -> Path:
    """The path the task gives after the label."""
    found = re.search(rf"^{re.escape(label)}(.+)$", task, re.MULTILINE)
    assert found is not None, label
    return Path(found[1])


def _write(path: Path, content: object) -> None:
    text = content if isinstance(content, str) else json.dumps(content)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _vision() -> str:
    bodies = {heading: f"The {heading.lower()} of a fox story." for heading in HEADINGS}
    bodies["Episodes"] = "\n\n".join(
        f"### Episode {number}\n\nA cliffhanger." for number in range(1, EPISODES + 1)
    )
    bodies["Design"] = "The design v6."
    bodies["Voices"] = f"- Narrator: {VOICE_NAME}"
    return "\n".join(f"## {name}\n\n{body}\n" for name, body in bodies.items())


def director(task: str, episode: str) -> dict[str, Any]:
    if task.startswith("Write the vision"):
        _write(_named(task, "Write it to: "), _vision())
        return {
            "decision": "done",
            "reason": "",
            "episodes": EPISODES,
            "design_id": "v6",
        }
    if task.startswith("Review the script"):
        return {"decision": "approve", "feedback": ""}
    return {"decision": "approve", "notes": ""}


def script_writer(task: str, episode: str) -> dict[str, Any]:
    _write(Path("script.md"), "One shot.")
    rows = [
        {"type": "VO", "speaker": "Narrator", "text": spoken(episode)},
        {"type": "SFX", "text": "a door creaks"},
    ]
    _write(Path("lines.json"), {"voices": {"Narrator": "fakeVoice"}, "rows": rows})
    _write(Path("bible-section.md"), f"A fox speaks in {episode}.")
    return {"summary": "written"}


def sound_producer(task: str, episode: str) -> dict[str, Any]:
    if task.startswith("Judge"):
        return {"retake": False, "reason": ""}
    sound = {
        "row": 1,
        "kind": "find",
        "file": "",
        "query": "door",
        "prompt": f"a door creaks in {episode}",
        "seconds": 1.0,
    }
    return {"sounds": [sound]}


def animator(task: str, episode: str) -> dict[str, Any]:
    captions = [{"start": 0.0, "end": 1.0, "text": spoken(episode)}]
    _write(_named(task, "Write the caption cues to: "), captions)
    shots = [{"id": "s1", "start": 0.0, "end": 1.0}]
    _write(_named(task, "Write the shot timings to: "), shots)
    return {"summary": "animated"}


def post_producer(task: str, episode: str) -> dict[str, Any]:
    _write(_named(task, "Write the post package to: "), f"A fox story, {episode}.")
    return {"summary": "finished"}


def safety_checker(task: str, episode: str) -> dict[str, Any]:
    return {"passed": True, "reason": ""}


_PLAYERS = {
    "director": director,
    "script-writer": script_writer,
    "sound-producer": sound_producer,
    "animator": animator,
    "post-producer": post_producer,
    "safety-checker": safety_checker,
}


def _role(instructions: str) -> str:
    return next(
        role
        for role in _PLAYERS
        if (_ROLES / f"{role}.md").read_text(encoding="utf-8") == instructions
    )


def main(folder: Path, arguments: list[str]) -> None:
    if "-p" not in arguments:
        sys.stdout.write(SIGNED_IN)
        return
    path = arguments[arguments.index("--system-prompt-file") + 1]
    role = _role(Path(path).read_text(encoding="utf-8"))
    task = sys.stdin.buffer.read().decode("utf-8")
    found = re.search(r"\bep-\d\d\b", task)
    episode = found[0] if found else ""
    hang = folder / "hang"
    if hang.exists() and hang.read_text() == f"{role} {episode}":
        (folder / "hanging").touch()
        time.sleep(120)
    print(json.dumps(result(structured_output=_PLAYERS[role](task, episode))))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
