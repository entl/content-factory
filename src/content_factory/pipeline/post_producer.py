"""The post-producer of the pipeline, as an agent role."""

from content_factory.pipeline.ports import (
    MAX_CAPTION_LENGTH,
    AgentFactory,
    EpisodeBrief,
)
from content_factory.pipeline.role_inputs import required_text
from content_factory.production.roles import POST_PRODUCER
from content_factory.production.schema import object_schema
from content_factory.video_check import EXPECTED

_RESULT = object_schema(summary={"type": "string"})


class RolePostProducer:
    def __init__(self, agents: AgentFactory) -> None:
        self._agents = agents

    def finish(self, brief: EpisodeBrief) -> None:
        paths = brief.paths
        required_text(paths.policy, paths.data_dir)
        paths.episode.mkdir(parents=True, exist_ok=True)
        agent = self._agents(working_folder=paths.serial, run_id=paths.slug)
        agent.run(POST_PRODUCER, _task(brief), _RESULT)
        # Checked here so that no final render is spent on an unpublishable episode.
        required_text(paths.post, paths.data_dir)


def _task(brief: EpisodeBrief) -> str:
    paths = brief.paths
    lines = [
        (
            f"Finish episode {paths.episode_id} of this serial: its sound mix and its "
            "post.md."
        ),
        "",
        f"Script: {paths.script}",
        f"Sound cues: {paths.sfx_cues}",
        f"Episode sources: {paths.episode / 'src'}",
        f"Design instructions: {brief.design.instructions}",
        f"Content policy: {paths.policy}",
        f"Playbook folder: {paths.playbook}",
        (
            "Automatic check report, which may not exist yet: "
            f"{paths.check_folder / 'report.json'}"
        ),
        f"Write the post package to: {paths.post}",
        "",
        (
            "Finish the cues and levels in the episode sources so that the voice stays "
            "clear and the final render meets these targets:"
        ),
        f"- loudness: {EXPECTED['loudness']}",
        f"- clipping: {EXPECTED['clipping']}",
        (
            "post.md is the exact caption to publish: the description, the hashtags "
            "and any label or disclosure text the content policy requires, with no "
            f"headings and no notes for the team, at most {MAX_CAPTION_LENGTH} "
            "characters."
        ),
        (
            "Download and buy nothing, leave the voice files alone and do not render "
            "the final video: the pipeline renders it."
        ),
    ]
    if brief.feedback:
        lines += [
            "",
            (
                "Feedback to act on. Change only what it needs. It may be about "
                "sounds or animation that were just redone; cues and levels must "
                "still be complete for the current sources:"
            ),
            brief.feedback,
        ]
    return "\n".join(lines) + "\n"
