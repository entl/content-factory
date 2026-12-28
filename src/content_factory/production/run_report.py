"""What a run used, over all its invocations."""

from collections.abc import Iterable, Mapping
from dataclasses import asdict
from typing import Any

from content_factory.production.state import RunState
from content_factory.report import escape

# The report's names for the counts in `model_usage`.
_TOKENS = {
    "input": "inputTokens",
    "output": "outputTokens",
    "cache_read": "cacheReadInputTokens",
    "cache_write": "cacheCreationInputTokens",
}


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _agents(attempts: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Attempts and duration for each role and requested model."""
    totals: dict[tuple[str, str], dict[str, Any]] = {}
    for attempt in attempts:
        role, model = attempt["role"], attempt["model"]
        total = totals.setdefault(
            (role, model),
            {
                "role": role,
                "model": model,
                "attempts": 0,
                "duration_seconds": 0.0,
                "attempts_without_usage": 0,
            },
        )
        total["attempts"] += 1
        total["duration_seconds"] = round(
            total["duration_seconds"] + attempt["duration_seconds"], 3
        )
        total["attempts_without_usage"] += not attempt.get("model_usage")
    return list(totals.values())


def _tokens(attempts: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Tokens for each role and the model that reports them."""
    totals: dict[tuple[str, str], dict[str, Any]] = {}
    for attempt in attempts:
        for model, usage in (attempt.get("model_usage") or {}).items():
            role = attempt["role"]
            total = totals.setdefault(
                (role, model),
                {"role": role, "model": model} | dict.fromkeys(_TOKENS, 0),
            )
            for name, source in _TOKENS.items():
                total[name] += _count(usage.get(source))
    return list(totals.values())


def build_report(
    state: RunState,
    attempts: list[dict[str, Any]],
    *,
    elevenlabs: Mapping[str, Any],
    serial_bytes: int,
    video_bytes: int | None,
) -> dict[str, Any]:
    agents = _agents(attempts)
    return {
        "outcome": state.outcome,
        "step": state.stage,
        "reason": state.reason,
        "agents": agents,
        "tokens": _tokens(attempts),
        "attempts_without_usage": sum(a["attempts_without_usage"] for a in agents),
        "elevenlabs": dict(elevenlabs),
        "renders": {
            "count": len(state.renders),
            "seconds": round(sum(r.seconds or 0 for r in state.renders), 3),
            "failed": sum(not r.succeeded for r in state.renders),
        },
        "script_rounds": state.script_rounds,
        "fix_rounds": state.fix_rounds,
        "waits": [asdict(wait) for wait in state.waits],
        "disk": {"serial_bytes": serial_bytes, "video_bytes": video_bytes},
        "checks": [asdict(check) for check in state.checks],
    }


def _row(values: Mapping[str, Any]) -> str:
    return "  " + ", ".join(
        f"{name.replace('_', ' ')}: {'none' if value is None else value}"
        for name, value in values.items()
    )


def report_text(report: Mapping[str, Any]) -> str:
    lines = [
        f"Outcome: {report['outcome']}",
        f"Step: {report['step']}",
        f"Reason: {report['reason'] or 'none'}",
        "Agent runs:",
        *[_row(agent) for agent in report["agents"]],
        "Tokens:",
        *[_row(tokens) for tokens in report["tokens"]],
        f"Attempts without usage data: {report['attempts_without_usage']}",
        "ElevenLabs:",
        _row(report["elevenlabs"]),
        "Renders:",
        _row(report["renders"]),
        f"Script rounds: {report['script_rounds']}",
        f"Video fix rounds: {report['fix_rounds']}",
        "Waits on the plan limit:",
        *[_row(wait) for wait in report["waits"]],
        "Disk:",
        _row(report["disk"]),
        "Latest automatic checks:",
        *[_row(check) for check in report["checks"]],
    ]
    # Reasons and messages come from agents and programs.
    return "".join(escape(line) + "\n" for line in lines)
