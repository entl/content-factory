"""The automatic video checks, as the `VideoChecker` of the runner."""

import json
from collections.abc import Callable
from pathlib import Path

from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import CheckResult, StepFailed
from content_factory.production.state import CheckRecord
from content_factory.video_check import CheckError


class ReportingVideoChecker:
    """Runs `check_video` and reads back the report it saves."""

    def __init__(self, check_video: Callable[[Path], bool]) -> None:
        self._check_video = check_video

    def check(self, paths: EpisodePaths) -> CheckResult:
        try:
            passed = self._check_video(paths.episode)
        except CheckError as error:
            raise StepFailed(str(error)) from None
        report = json.loads((paths.check_folder / "report.json").read_bytes())
        return CheckResult(
            passed,
            [
                CheckRecord(c["id"], c["status"], c["measured"], c["message"])
                for c in report["checks"]
            ],
        )
