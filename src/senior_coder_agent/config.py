import json
import os
import re
from collections.abc import Iterable
from typing import Literal

type Autonomy = Literal["manual", "unattended"]

REPOSITORIES_ENV_VAR = "SENIOR_CODER_REPOSITORIES"
VERIFICATION_COMMANDS_ENV_VAR = "SENIOR_CODER_VERIFICATION_COMMANDS"

_REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def normalize_repositories(repositories: Iterable[str]) -> tuple[str, ...]:
    normalized = tuple(repository.strip() for repository in repositories)
    if any(not _REPOSITORY_PATTERN.fullmatch(repository) for repository in normalized):
        raise ValueError(f"{REPOSITORIES_ENV_VAR} must contain only owner/repo values")
    return _unique(normalized)


def configured_repositories() -> tuple[str, ...]:
    value = os.getenv(REPOSITORIES_ENV_VAR, "")
    if not value.strip():
        return ()
    return normalize_repositories(value.split(","))


def normalize_verification_commands(commands: Iterable[str]) -> tuple[str, ...]:
    normalized = tuple(commands)
    if any(
        not command
        or command != command.strip()
        or any(character in command for character in ("\n", "\r", "\0", "`"))
        for command in normalized
    ):
        raise ValueError(
            f"{VERIFICATION_COMMANDS_ENV_VAR} must contain non-empty, single-line commands"
        )
    if any(
        "git push" in command or "gh pr create" in command
        for command in normalized
    ):
        raise ValueError(
            f"{VERIFICATION_COMMANDS_ENV_VAR} must not contain external write commands"
        )
    return _unique(normalized)


def configured_verification_commands() -> tuple[str, ...]:
    value = os.getenv(VERIFICATION_COMMANDS_ENV_VAR, "").strip()
    if not value:
        return ()
    try:
        decoded: object = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{VERIFICATION_COMMANDS_ENV_VAR} must be a JSON array of command strings"
        ) from error
    if not isinstance(decoded, list):
        raise ValueError(f"{VERIFICATION_COMMANDS_ENV_VAR} must be a JSON array")
    commands: list[str] = []
    for item in decoded:
        if not isinstance(item, str):
            raise ValueError(
                f"{VERIFICATION_COMMANDS_ENV_VAR} must contain only command strings"
            )
        commands.append(item)
    return normalize_verification_commands(commands)
