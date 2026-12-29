"""The script writer of the pipeline, as an agent role."""

from content_factory.pipeline.casting import Cast
from content_factory.pipeline.ports import AgentFactory, Casting, EpisodeBrief
from content_factory.pipeline.role_inputs import required_text, script_references
from content_factory.production.roles import SCRIPT_WRITER
from content_factory.production.schema import object_schema

_RESULT = object_schema(summary={"type": "string"})


class RoleScriptWriter:
    def __init__(
        self, agents: AgentFactory, max_credits_per_take: int, casting: Casting
    ) -> None:
        self._agents = agents
        self._casting = casting
        self._max_credits = max_credits_per_take

    def write(self, brief: EpisodeBrief) -> None:
        paths = brief.paths
        required_text(paths.policy, paths.data_dir)
        cast = self._casting.cast(paths)
        paths.episode.mkdir(parents=True, exist_ok=True)
        agent = self._agents(working_folder=paths.episode, run_id=paths.slug)
        task = _task(brief, self._max_credits, cast)
        agent.run(SCRIPT_WRITER, task, _RESULT)


def _task(brief: EpisodeBrief, max_credits: int, cast: Cast) -> str:
    paths = brief.paths
    lines = [
        f"Write the script of episode {paths.episode_id} of this serial.",
        "",
        *script_references(brief),
        (
            f"Credit limit of one voice take: {max_credits} "
            "(one credit per character of spoken text, audio tags included)"
        ),
        "",
        "The serial's speakers, with their voice names and voice IDs:",
        *(
            f"- {speaker}: {voice.name}, {voice.id}"
            for speaker, voice in cast.speakers.items()
        ),
        "Use no other voice.",
        "",
        "Write these three files:",
        (
            f"- {paths.script}: the shot table, spoken lines, SFX cues, on-screen "
            "text and estimated credit cost"
        ),
        f"- {paths.lines}: the spoken lines and cues",
        (
            f"- {paths.bible_section}: the bible section, which states the facts, "
            "characters and events this episode establishes, as plain text or lists "
            "with no headings. Bring it up to date whenever the script changes."
        ),
    ]
    if brief.feedback:
        lines += ["", "Feedback to act on:", brief.feedback]
    return "\n".join(lines) + "\n"
