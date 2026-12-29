"""`content-factory measure-episode`: connects the production line to the PC."""

import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from content_factory.agent_run import Outcome as AgentOutcome
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.episode import EpisodePaths, serial_slug
from content_factory.production.exclusive import ExclusiveRenderer
from content_factory.production.ports import Owner
from content_factory.production.preflight import load_design
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.production.report_files import report_path, write_report
from content_factory.production.run_store import FileRunStore, run_lock
from content_factory.production.runner import Runner
from content_factory.production.state import Outcome, RunState, Wait
from content_factory.production.steps import Steps
from content_factory.production.video_checker import ReportingVideoChecker
from content_factory.production.voice_shop import ElevenLabsVoiceShop
from content_factory.settings import DATA_DIR, load_settings
from content_factory.voice import load_voice_settings

DESIGN_ID = "v6"
EPISODE_ID = "ep-01"


def measure_episode(
    idea: str,
    owner: Owner,
    run_role: Callable[..., AgentOutcome],
    check_video: Callable[[Path], bool],
) -> bool:
    """Start or continue the idea's run. True when the director approved the video."""
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    paths = EpisodePaths(data_dir, serial_slug(idea), EPISODE_ID)
    with run_lock(paths):
        store = FileRunStore(paths)
        state = store.load()
        if state is not None and state.finished:
            # An earlier report may be stale: the invocation that finished the
            # run can have failed or been killed before writing its own.
            write_report(paths, state)
        else:
            settings = load_voice_settings()
            design = load_design(paths, DESIGN_ID)
            if state is None:
                state = RunState.new(uuid.uuid4().hex, idea)
                store.save(state)
            state.resume()
            store.save(state)
            agent = ClaudeAgent(
                run_role,
                data_dir=data_dir,
                working_folder=paths.serial,
                run_id=state.run_id,
            )
            voice = ElevenLabsVoiceShop(paths.slug, paths.episode_id)
            Runner(
                paths=paths,
                design=design,
                store=store,
                owner=owner,
                steps=Steps.of(agent, voice.quote, settings.max_credits_per_take),
                voice=voice,
                renderer=ExclusiveRenderer(CommandRenderer(RenderMode.FINAL)),
                checker=ReportingVideoChecker(check_video),
            ).run(state)
            write_report(paths, state)
        owner.tell(_ending(state, paths))
        owner.tell(f"Report: {report_path(paths)}")
        return state.outcome == Outcome.APPROVED


def _ending(state: RunState, paths: EpisodePaths) -> str:
    match state.outcome:
        case Outcome.APPROVED:
            return f"Approved: {paths.video}"
        case Outcome.STOPPED:
            return f"Stopped: {state.reason}"
        case Outcome.PAUSED:
            return (
                f"Paused at {state.stage}: {state.reason}\n"
                f"The plan limit resets {_reset(state.waits[-1])}. "
                "Run the same command again to continue."
            )
        case Outcome.DECLINED:
            return (
                f"Nothing was bought: {state.reason}. "
                "Run the same command again to continue."
            )
        case _:
            return f"Failed at {state.stage}: {state.reason}"


def _reset(wait: Wait) -> str:
    if wait.resets_at is not None:
        local = datetime.fromisoformat(wait.resets_at).astimezone()
        return f"at {local:%Y-%m-%d %H:%M} local time"
    return wait.reset_text or "at an unknown time"
