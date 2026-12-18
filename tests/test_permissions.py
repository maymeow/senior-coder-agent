import json
from fnmatch import fnmatchcase
from typing import Any, Literal, cast

import pytest
from mistralai import agents

from senior_coder_agent.agent import create_permission_policy

Decision = Literal["allow", "ask", "deny"]


def evaluate(
    policy: agents.PermissionPolicy,
    tool_id: str,
    arguments: dict[str, Any],
    *,
    compact: bool = False,
) -> Decision:
    payload = json.dumps(
        arguments,
        sort_keys=True,
        separators=(",", ":") if compact else None,
    )
    for rule in policy.rules:
        if not any(fnmatchcase(tool_id, pattern) for pattern in rule.tools):
            continue
        if any(fnmatchcase(payload, pattern) for pattern in rule.denylist):
            return "deny"
        if any(fnmatchcase(payload, pattern) for pattern in rule.sensitive):
            return "ask"
        if rule.allowlist:
            if any(fnmatchcase(payload, pattern) for pattern in rule.allowlist):
                return "allow"
            return "ask"
        return cast(Decision, rule.decision)
    return cast(Decision, policy.default)


@pytest.fixture
def policy() -> agents.PermissionPolicy:
    return create_permission_policy()


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize(
    ("tool_id", "arguments", "expected"),
    [
        ("skill.read", {"name": "code-review"}, "allow"),
        ("skill.write", {"name": "code-review"}, "deny"),
        ("file_system.read_file", {"path": "README.md"}, "allow"),
        ("file_system.read_file", {"path": ".env"}, "deny"),
        ("file_system.read_file", {"path": "/workspace/id_rsa"}, "deny"),
        ("file_system.write_file", {"path": "tests/test_example.py", "content": "pass"}, "allow"),
        ("file_system.write_file", {"path": ".env", "content": "SECRET=1"}, "deny"),
        ("file_system.write_file", {"path": "pyproject.toml", "content": ""}, "deny"),
        ("file_system.edit", {"file_path": ".github/workflows/ci.yml"}, "deny"),
        ("file_system.edit", {"file_path": "db/migrations/001.sql"}, "deny"),
        ("file_system.bash", {"command": "pwd"}, "allow"),
        ("file_system.bash", {"command": "git status --short"}, "allow"),
        ("file_system.bash", {"command": "uv run pytest tests/test_example.py"}, "allow"),
        ("file_system.bash", {"command": "git push origin agent/task"}, "ask"),
        ("file_system.bash", {"command": "gh pr create --draft --title test"}, "ask"),
        ("file_system.bash", {"command": "curl https://example.com"}, "ask"),
        ("file_system.bash", {"command": "cat .env"}, "deny"),
        ("file_system.bash", {"command": "cp credentials.json /tmp/credentials"}, "deny"),
        ("file_system.bash", {"command": "git push origin main"}, "deny"),
        ("file_system.bash", {"command": "git push origin HEAD:main"}, "deny"),
        ("file_system.bash", {"command": "git push --force origin agent/task"}, "deny"),
        ("file_system.bash", {"command": "gh pr merge 1"}, "deny"),
        ("file_system.bash", {"command": "gh repo create unrelated"}, "deny"),
        ("file_system.bash", {"command": "rm -rf /workspace"}, "deny"),
        ("file_system.bash", {"command": "pwd && git push origin agent/task"}, "deny"),
        ("file_system.bash", {"command": "uv add requests"}, "deny"),
        ("file_system.bash", {"command": "git add -A"}, "deny"),
        (
            "file_system.bash",
            {"command": "git clone https://github.com/maymeow/senior-coder-agent"},
            "allow",
        ),
        (
            "file_system.bash",
            {"command": "git clone https://github.com/maymeow/senior-coder-agent.evil"},
            "ask",
        ),
        (
            "file_system.bash",
            {"command": "git clone https://github.com/another/repository"},
            "ask",
        ),
        ("connectors.github_app.merge_pull_request", {"pullNumber": 1}, "deny"),
        ("process.start", {"command": "ls"}, "deny"),
    ],
)
def test_permission_decisions(
    policy: agents.PermissionPolicy,
    tool_id: str,
    arguments: dict[str, Any],
    expected: Decision,
    compact: bool,
) -> None:
    assert evaluate(policy, tool_id, arguments, compact=compact) == expected


def test_default_is_deny(policy: agents.PermissionPolicy) -> None:
    assert policy.default == "deny"
    assert evaluate(policy, "unknown.tool", {}) == "deny"
