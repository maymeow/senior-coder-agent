"""The decisions the SDK engine really makes, not a reimplementation of its rules."""

import pytest
from mistralai import agents

from senior_coder_agent.agent import create_permission_policy
from tests.engine import REPOSITORY, Outcome, bash, outcomes, write

ALLOWED = [
    "pwd",
    "git status --short",
    "cat README.md",
    'grep -rE "a|b" src',
    'git commit -m "fix a -> b; keep c"',
    'git commit -m "Fix oauth typo in pyproject.toml notes"',
    'git commit -m "Fix x\n\nBody"',
    "git checkout -b agent/fix-domain",
    "git checkout agent/fix-domain",
    "git ls-remote origin",
    "git status 2>&1",
    "true",
    "true 2>&1",
    f"git clone https://github.com/{REPOSITORY} .",
]

GUARDED = [
    "cd app && uv run pytest",
    "git status; evil",
    "git status | sh",
    "git status > /tmp/x",
    "git status\nevil",
    'git commit -m "$(evil)"',
    'git commit -m "`evil`"',
    "git status $'\\'' ; evil #'",
    "git status 'open",
    "cat .env",
    "cat app/.env.local",
    "git show HEAD:.env",
    "grep x --file=id_rsa",
    "git add pyproject.toml",
    "git add .github/workflows/ci.yml",
    "rg --pre evil x",
    "git diff --output=x",
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin HEAD:refs/heads/master",
    "git push --force origin agent/task",
    "git push --forc origin agent/task",
    "git push --force-with-lease origin agent/task",
    "git push -uf origin agent/task",
    "git push origin +agent/task",
    "git push origin :agent/task",
    "git push --delete origin agent/task",
]

DENIED = [
    "rm -rf /workspace",
    "git add -A",
    "git add .",
    "git reset --hard",
    "gh pr merge 1",
    "gh repo create unrelated",
    "uv add requests",
]

UNLISTED = [
    'sh -c "ls /etc"',
    'python3 -c "find x"',
    "find . -delete",
    "find . -exec sh -c evil {} +",
    "lsof",
    "git remote -v add evil https://example.com",
    "git fetch https://example.com/x",
    "git -C app status",
    "curl https://example.com",
    "git clone https://github.com/another/repository",
    f"git clone https://github.com/{REPOSITORY}.evil",
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "manual", "unattended"),
    [
        *((command, "run", "run") for command in ALLOWED),
        *((command, "guard", "guard") for command in GUARDED),
        *((command, "deny", None) for command in DENIED),
        *((command, "ask", "guard") for command in UNLISTED),
        ("git push -u origin agent/fix-domain", "ask", "guard"),
        ("gh pr create --draft --head agent/x --title t", "ask", "guard"),
    ],
)
async def test_command_decisions(
    command: str, manual: Outcome, unattended: Outcome | None
) -> None:
    assert await outcomes(bash(command)) == [manual]
    result = await outcomes(bash(command), autonomy="unattended")
    if unattended is None:
        assert result[0] in {"deny", "guard"}
    else:
        assert result == [unattended]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        ("a.py", "import os\nx = os.environ['A']\n", "run"),
        ("a.js", "const p = process.env.PORT\n", "run"),
        ("h.py", "h = {'authorization': token}  # oauth\n", "run"),
        ("README.md", "Edit .env and pyproject.toml\n", "run"),
        (".env.example", "A=\n", "run"),
        ("docs/domain/environment.md", "x", "run"),
        (".env", "SECRET=1", "guard"),
        ("app/../.env", "SECRET=1", "guard"),
        ("pyproject.toml", "x", "guard"),
        (".github/workflows/ci.yml", "x", "guard"),
        ("db/migrations/001.sql", "x", "guard"),
        ("src/auth/login.py", "x", "guard"),
        (".git/hooks/pre-commit", "x", "guard"),
    ],
)
async def test_write_decisions(path: str, content: str, expected: Outcome) -> None:
    assert await outcomes(write(path, content)) == [expected]


@pytest.mark.asyncio
async def test_read_and_edit_decisions() -> None:
    call = agents.testing.call
    assert await outcomes(
        write("a.py", "x = 1\n"),
        call("read_file", path="a.py"),
        call("edit", file_path="a.py", old_string="1", new_string="os.environ"),
        call("read_file", path=".env"),
        call("edit", file_path="uv.lock", old_string="1", new_string="2"),
    ) == ["run", "run", "run", "guard", "guard"]


@pytest.mark.asyncio
async def test_configured_checks_are_allowed_exactly_as_written() -> None:
    quoted = 'echo "a b" [x]*'
    chained = "ls && echo ok"
    assert await outcomes(
        bash(quoted), bash(chained), bash(f"{chained} && evil"), checks=(quoted, chained)
    ) == ["run", "run", "guard"]


def test_default_is_deny() -> None:
    assert create_permission_policy(repositories=(), verification_commands=()).default == "deny"
