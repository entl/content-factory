"""The environment given to programs that must not see the factory's secrets."""

import os
import re
from pathlib import Path

from content_factory.settings import VARIABLES

_REMOVED = {"AWS_BEARER_TOKEN_BEDROCK", "CLAUDECODE"}
_REMOVED_PREFIXES = ("ANTHROPIC_", "CLAUDE_")
_KEPT = {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_GIT_BASH_PATH"}

# What CLAUDE_CODE_SUBPROCESS_ENV_SCRUB would hide from a role's commands. It
# cannot be set, as it turns bypassPermissions off.
_CREDENTIAL_NAME = re.compile(
    r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|ACCESS_KEY|PRIVATE_KEY"
    r"|CONNECTION_STRING|WEBHOOK|_KEY$|_PASS$|_PWD$"
    # PAT (personal access token) as a whole word, so that PATH stays.
    r"|(?:^|_)PAT(?:_|$)",
    re.IGNORECASE,
)
# A token, or a URL that carries a password.
_CREDENTIAL_VALUE = re.compile(r"sk-ant-|://[^/\s@]*:[^/\s@]+@")


def filtered_environment() -> dict[str, str]:
    """This process's environment without what looks like a credential."""
    removed = _REMOVED | {variable.name for variable in VARIABLES}
    environment = {}
    for name, value in os.environ.items():
        upper = name.upper()
        if upper not in _KEPT:
            if upper in removed or upper.startswith(_REMOVED_PREFIXES):
                continue
            # Proxies stay, as a run may need them to reach the network.
            if not upper.endswith("_PROXY") and (
                _CREDENTIAL_NAME.search(name) or _CREDENTIAL_VALUE.search(value)
            ):
                continue
        environment[name] = value
    return environment


def claude_config_folder(cwd: Path) -> Path:
    """Where Claude Code, started in `cwd`, keeps its sign-in and its own files."""
    given = os.environ.get("CLAUDE_CONFIG_DIR")
    # A relative one is relative to where Claude Code runs.
    return (cwd / given if given else Path.home() / ".claude").resolve()
