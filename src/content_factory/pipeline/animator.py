"""The animator of the pipeline, as an agent role."""

from content_factory.episode_files import CAPTIONS, CUE_FORMATS, SHOTS, VOICE, WORDS
from content_factory.pipeline.ports import AgentFactory, EpisodeBrief
from content_factory.pipeline.role_inputs import required_text
from content_factory.production.roles import ANIMATOR
from content_factory.production.schema import object_schema

_RESULT = object_schema(summary={"type": "string"})


class RoleAnimator:
    def __init__(self, agents: AgentFactory) -> None:
        self._agents = agents

    def animate(self, brief: EpisodeBrief) -> None:
        paths = brief.paths
        required_text(paths.policy, paths.data_dir)
        paths.episode.mkdir(parents=True, exist_ok=True)
        # The serial folder: it writes the serial's assets and the episode.
        agent = self._agents(working_folder=paths.serial, run_id=paths.slug)
        agent.run(ANIMATOR, _task(brief), _RESULT)


def _task(brief: EpisodeBrief) -> str:
    paths = brief.paths
    lines = [
        f"Animate episode {paths.episode_id} of this serial.",
        "",
        f"Design instructions: {brief.design.instructions}",
        f"Design kit: {brief.design.kit}",
        f"Content policy: {paths.policy}",
        f"Playbook folder: {paths.playbook}",
        f"Script: {paths.script}",
        f"Spoken lines and cues: {paths.lines}",
        f"Voice: {paths.episode / VOICE}",
        f"Voice timings: {paths.episode / WORDS}",
        f"Serial assets folder: {paths.assets}",
        f"Write the episode sources to: {paths.episode / 'src'}",
        f"Write the caption cues to: {paths.episode / CAPTIONS}",
        f"Write the shot timings to: {paths.episode / SHOTS}",
        CUE_FORMATS,
        "",
        _assets_instruction(brief),
        (
            "The sound effects are being made at the same time: neither wait for "
            "them nor depend on them. The silent render must work without any SFX "
            "file."
        ),
    ]
    if brief.feedback:
        lines += [
            "",
            "Feedback to act on. Change only what it needs:",
            brief.feedback,
        ]
    return "\n".join(lines) + "\n"


def _assets_instruction(brief: EpisodeBrief) -> str:
    if brief.paths.is_first_episode:
        return (
            "This is the first episode: first make the serial assets (characters, "
            "places, props) in the serial assets folder."
        )
    return (
        "Reuse the serial assets in the serial assets folder. Add only what is "
        "missing and leave existing ones unchanged."
    )
