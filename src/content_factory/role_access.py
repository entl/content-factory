"""What a run may do: everything, the web and its folder, or its folder only.

The limits of a confined run are Claude Code's own `--restricted` mode, which keeps
the file tools inside the working folder. `scripts/check_web_role.py` proves
them on the real program; run it after an update of Claude Code.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from content_factory.environment import claude_config_folder
from content_factory.settings import is_within, repository_roots


class Access(Protocol):
    """The part of a run that depends on what its role may reach."""

    @property
    def arguments(self) -> tuple[str, ...]: ...

    @property
    def environment(self) -> Mapping[str, str]: ...

    def folder(self, working_folder: Path) -> Path:
        """Where the run starts. Raises ValueError for a folder it must not get."""
        ...

    def task(self, text: str) -> str:
        """The task as sent to Claude Code."""
        ...


@dataclass(frozen=True)
class _ShellAccess:
    """Every tool, with the rights of the account: nothing is limited."""

    arguments: tuple[str, ...] = (
        "--permission-mode",
        "bypassPermissions",
        "--permission-prompts",
        "none",
    )
    environment: Mapping[str, str] = MappingProxyType({})

    def folder(self, working_folder: Path) -> Path:
        return working_folder

    def task(self, text: str) -> str:
        return text


# All that exists in a confined run: no shell, no writing, and nothing that acts
# beyond the run. A list of what is allowed, so that tools Claude Code adds later
# stay out. A run that reads text from strangers gets the web ones too; one that
# holds something private gets the file ones only, so that it cannot send it out.
_FILE_TOOLS = ("Read", "Grep", "Glob")
_WEB_TOOLS = ("WebSearch", "WebFetch")


@dataclass(frozen=True)
class _ConfinedAccess:
    """Reading files inside the working folder, and the web when `web` names it."""

    web: tuple[str, ...]

    @property
    def arguments(self) -> tuple[str, ...]:
        # Approved ahead: the web tools only. The file tools need no rule inside
        # the working folder, and one would not open anything outside it.
        approved = ("--allowedTools", ",".join(self.web)) if self.web else ()
        return (
            # Confines the file tools. Refuses bypassPermissions.
            "--restricted",
            "--tools",
            ",".join((*self.web, *_FILE_TOOLS)),
            # Denies at once whatever is not approved, instead of asking.
            "--permission-mode",
            "dontAsk",
            "--permission-prompts",
            "none",
            *approved,
        )

    # Without it, `@path` in the task attaches a file with no tool call.
    environment: Mapping[str, str] = MappingProxyType(
        {"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1"}
    )

    def folder(self, working_folder: Path) -> Path:
        # The real location, so that a link cannot hide what it leads to.
        folder = working_folder.resolve()
        problem = _exposure(folder)
        if problem:
            raise ValueError(
                f"the working folder of a confined role {problem}: {folder}"
            )
        return folder

    def task(self, text: str) -> str:
        # A leading `/` runs a command or a skill; after a blank line it is text.
        return f"\n{text}" if text.startswith("/") else text


def _exposure(folder: Path) -> str | None:
    """Why reading all of `folder` could give away credentials."""
    if folder.parent == folder:
        return "is the root of a drive or filesystem"
    config = claude_config_folder(folder)
    for protected, name in (
        (Path.home(), "the home folder"),
        (config, "Claude Code's configuration folder"),
        *((root, "the repository") for root in repository_roots()),
    ):
        if is_within(protected.resolve(), folder):
            return f"is or contains {name}"
    if config.exists() and is_within(folder, config):
        return "is inside Claude Code's configuration folder"
    if os.path.lexists(folder / ".env"):
        return "has a .env"
    return None


_SHELL = _ShellAccess()
_WEB = _ConfinedAccess(_WEB_TOOLS)
_FOLDER = _ConfinedAccess(())


def access_for(reads_web: bool, folder_only: bool) -> Access:
    """`folder_only` wins: it is the narrowest, whatever the role reads."""
    if folder_only:
        return _FOLDER
    return _WEB if reads_web else _SHELL
