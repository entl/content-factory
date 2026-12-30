"""The format of `vision.md` (roles/director.md), its check and the bible."""

import re
from pathlib import Path
from typing import Self

from content_factory.files import UnusableText, read_text
from content_factory.pipeline.ports import UnusableVision

MIN_EPISODES, MAX_EPISODES = 3, 5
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
_BIBLE_HEADINGS = (
    "Characters",
    "World rules",
    "Design",
    "Voices",
    "Content limits",
)
_NARRATOR = "Narrator"
_SPEAKER_LINE = re.compile(r"-[ \t]+([^:]+?)[ \t]*:[ \t]*(\S.*?)[ \t]*")


class VisionDocument:
    """A vision that has every section, its episodes and its design."""

    def __init__(self, text: str, episodes: int, design_id: str) -> None:
        """Raises `UnusableVision`."""
        found = _sections(text, level=2)
        problems = []
        self._sections: dict[str, str] = {}
        for heading in HEADINGS:
            bodies = [body for name, body in found if name == heading]
            if not bodies:
                problems.append(f"## {heading} is missing")
            elif len(bodies) > 1:
                problems.append(f"## {heading} appears more than once")
            elif not bodies[0]:
                problems.append(f"## {heading} is blank")
            else:
                self._sections[heading] = bodies[0]
        if "Episodes" in self._sections:
            problems += _episode_problems(self._sections["Episodes"], episodes)
        self.speakers: dict[str, str] = {}  # speaker to voice name
        if "Voices" in self._sections:
            self.speakers, wrong = _speakers(self._sections["Voices"])
            problems += wrong
        self._design_id = design_id
        design = self._sections.get("Design")
        if design is not None and not _whole(design_id).search(design):
            problems.append(f"## Design does not name the design {design_id}")
        if problems:
            raise UnusableVision(f"vision.md: {'; '.join(problems)}")

    @classmethod
    def read(cls, path: Path, episodes: int, design_id: str) -> Self:
        """Raises `UnusableVision`."""
        try:
            text = read_text(path)
        except UnusableText as error:
            raise UnusableVision(f"vision.md {error}") from None
        return cls(text, episodes, design_id)

    def bible(self, title: str, design_id: str) -> str:
        """What stays the same across the serial's episodes, copied unchanged.

        Only the design is named as `design_id`: it may have been published under
        another name than the vision was written for.
        """
        copied = dict(self._sections)
        copied["Design"] = _whole(self._design_id).sub(design_id, copied["Design"])
        sections = (
            f"## {heading}\n\n{copied[heading]}\n" for heading in _BIBLE_HEADINGS
        )
        return "\n".join((f"# Bible: {title}\n", *sections))


def bible_speakers(text: str) -> tuple[dict[str, str], list[str]]:
    """Each speaker's voice name in a bible, and what is wrong with the section."""
    bodies = [body for name, body in _sections(text, level=2) if name == "Voices"]
    if len(bodies) != 1:
        return {}, ["it needs the heading ## Voices exactly once"]
    return _speakers(bodies[0])


def _speakers(section: str) -> tuple[dict[str, str], list[str]]:
    speakers: dict[str, str] = {}
    problems = []
    for line in section.splitlines():
        if not line.strip():
            continue
        match = _SPEAKER_LINE.fullmatch(line.strip())
        if match is None:
            problems.append("## Voices has a line that is not - <speaker>: <voice>")
        elif match[1] in speakers:
            problems.append(f"## Voices names {match[1]} twice")
        else:
            speakers[match[1]] = match[2]
    if _NARRATOR not in speakers:
        problems.append(f"## Voices has no line for {_NARRATOR}")
    return speakers, problems


def _sections(text: str, *, level: int) -> list[tuple[str, str]]:
    """The headings of that level, each with its text up to the next such heading.

    A heading of a higher level ends a section too.
    """
    heading = re.compile(rf"(#{{1,{level}}})[ \t]+(.*?)\s*$")
    sections: list[tuple[str, list[str]]] = []
    inside = False
    for line in text.splitlines(keepends=True):
        if match := heading.match(line):
            inside = len(match[1]) == level
            if inside:
                sections.append((match[2], []))
        elif inside:
            sections[-1][1].append(line)
    return [(name, _without_blank_edges(lines)) for name, lines in sections]


def _without_blank_edges(lines: list[str]) -> str:
    filled = [number for number, line in enumerate(lines) if line.strip()]
    if not filled:
        return ""
    return "".join(lines[filled[0] : filled[-1] + 1]).rstrip("\r\n")


def _episode_problems(text: str, episodes: int) -> list[str]:
    found = _sections(text, level=3)
    expected = [f"Episode {number}" for number in range(1, episodes + 1)]
    if [name for name, _ in found] != expected:
        wanted = f"### Episode 1 to ### Episode {episodes}"
        return [f"## Episodes must have the headings {wanted}"]
    return [f"### {name} is blank" for name, body in found if not body]


def _whole(design_id: str) -> re.Pattern[str]:
    """Finds the id as a whole, not as part of a longer one."""
    return re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(design_id)}(?![A-Za-z0-9_-])")
