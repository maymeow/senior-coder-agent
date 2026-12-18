import json
from fnmatch import fnmatchcase

import pytest

from senior_coder_agent.agent import command_patterns


def command_payload(command: str, *, compact: bool = False) -> str:
    """Serialize a bash tool call the way the permission policy evaluates it."""
    return json.dumps(
        {"command": command},
        sort_keys=True,
        separators=(",", ":") if compact else None,
    )


def test_command_patterns_returns_exact_and_arguments_patterns() -> None:
    patterns = command_patterns("pwd")
    assert isinstance(patterns, tuple)
    assert len(patterns) == 2
    assert all(isinstance(pattern, str) for pattern in patterns)


@pytest.mark.parametrize("compact", [False, True])
def test_pwd_exact_command_pattern(compact: bool) -> None:
    exact, _ = command_patterns("pwd")
    assert exact == '*"command":*"pwd"*'
    assert fnmatchcase(command_payload("pwd", compact=compact), exact)


@pytest.mark.parametrize("compact", [False, True])
def test_pwd_arguments_pattern(compact: bool) -> None:
    _, with_arguments = command_patterns("pwd")
    assert with_arguments == '*"command":*"pwd *'
    assert fnmatchcase(command_payload("pwd /workspace", compact=compact), with_arguments)
    assert not fnmatchcase(command_payload("pwd", compact=compact), with_arguments)


@pytest.mark.parametrize("compact", [False, True])
def test_git_status_exact_command_pattern(compact: bool) -> None:
    exact, _ = command_patterns("git status")
    assert exact == '*"command":*"git status"*'
    assert fnmatchcase(command_payload("git status", compact=compact), exact)


@pytest.mark.parametrize("compact", [False, True])
def test_git_status_arguments_pattern(compact: bool) -> None:
    _, with_arguments = command_patterns("git status")
    assert with_arguments == '*"command":*"git status *'
    assert fnmatchcase(command_payload("git status --short", compact=compact), with_arguments)
    assert not fnmatchcase(command_payload("git status", compact=compact), with_arguments)
