import os
from collections.abc import Iterable
from importlib import resources
from pathlib import Path

from mistralai import agents

from senior_coder_agent.config import (
    Autonomy,
    configured_repositories,
    configured_verification_commands,
    normalize_repositories,
    normalize_verification_commands,
)
from senior_coder_agent.verification import (
    UNATTENDED_COMMAND_PREFIXES,
    VerificationGuard,
)

AGENT_NAME = "senior-coder-agent"
MODEL = "mistral-large-4"
AUTONOMY_ENV_VAR = "SENIOR_CODER_AUTONOMY"
SKILLS_DIR = Path(__file__).with_name("skills")
SKILL_NAMES = ("code-review", "test-strategy", "systematic-debugging")

READ_DENYLIST = (
    "*.env*",
    "*.pem*",
    "*id_rsa*",
    "*id_ed25519*",
    "*credentials.json*",
    "*secrets.yaml*",
    "*secrets.yml*",
    "*service-account*.json*",
)

WRITE_DENYLIST = (
    *READ_DENYLIST,
    "*pyproject.toml*",
    "*uv.lock*",
    "*package.json*",
    "*pnpm-lock.yaml*",
    "*requirements*.txt*",
    "*go.mod*",
    "*go.sum*",
    "*Cargo.toml*",
    "*Cargo.lock*",
    "*.github/workflows/*",
    "*Dockerfile*",
    "*docker-compose*",
    "*terraform/*",
    "*k8s/*",
    "*migrations/*",
    "*alembic/versions/*",
    "*/auth/*",
    "*auth.py*",
    "*oauth*",
    "*authentication*",
    "*authorization*",
    "*generated/*",
    "*.generated.*",
    "*.gen.*",
)

SHELL_DENYLIST = (
    *WRITE_DENYLIST,
    "*&&*",
    "*||*",
    "*;*",
    "*|*",
    "*`*",
    "*$(*",
    "*>*",
    "*<*",
    "*\\n*",
    "*\\r*",
    "*rm *",
    "*/rm *",
    "*rmdir*",
    "*sudo *",
    "*git clean*",
    "*git reset*",
    "*git branch -d*",
    "*git branch -D*",
    "*git tag -d*",
    "*git add -A*",
    "*git add .*",
    "*push*main*",
    "*push*master*",
    "*push*--force*",
    "*push* -f*",
    "*push*--mirror*",
    "*push*--all*",
    "*push*--delete*",
    "*push* -d*",
    "*gh pr merge*",
    "*gh pr close*",
    "*gh issue close*",
    "*gh issue delete*",
    "*gh repo create*",
    "*gh repo delete*",
    "*gh release delete*",
    "*uv add*",
    "*pip install*",
    "*npm install*",
    "*pnpm add*",
    "*go get*",
    "*cargo add*",
)

SHELL_SENSITIVE = (
    "*git push*",
    "*gh pr create*",
    "*gh api*",
    "*curl*",
    "*wget*",
    "*git pull*",
)

UNATTENDED_SHELL_SENSITIVE = (
    "*gh api*",
    "*curl*",
    "*wget*",
    "*git pull*",
)

UNATTENDED_DENYLIST = (
    *SHELL_DENYLIST,
    "*gh pr create*--repo*",
    "*gh pr create*--head main*",
    "*gh pr create*--head master*",
)

SAFE_COMMAND_PREFIXES = (
    "pwd",
    "ls",
    "find",
    "rg",
    "grep",
    "git status",
    "git diff",
    "git log",
    "git show",
    "git branch --show-current",
    "git rev-parse",
    "git remote -v",
    "git fetch",
    "git checkout -b",
    "git switch -c",
    "git add",
    "git commit",
    "gh pr view",
    "gh pr list",
    "gh pr checks",
    "gh run view",
    "gh run list",
)


def command_patterns(prefix: str) -> tuple[str, str]:
    return f'*"command":*"{prefix}"*', f'*"command":*"{prefix} *'


def command_prefix_patterns(prefix: str) -> tuple[str, str]:
    return f'{{"command": "{prefix}*', f'{{"command":"{prefix}*'


def create_permission_policy(
    autonomy: Autonomy = "manual",
    repositories: Iterable[str] | None = None,
    verification_commands: Iterable[str] | None = None,
) -> agents.PermissionPolicy:
    repos = (
        configured_repositories()
        if repositories is None
        else normalize_repositories(repositories)
    )
    checks = (
        configured_verification_commands()
        if verification_commands is None
        else normalize_verification_commands(verification_commands)
    )
    clone_prefixes = tuple(
        prefix
        for repository in repos
        for prefix in (
            f"git clone https://github.com/{repository}",
            f"gh repo clone {repository}",
        )
    )
    allowlist: tuple[str, ...] = tuple(
        pattern
        for prefix in (*SAFE_COMMAND_PREFIXES, *clone_prefixes, *checks)
        for pattern in command_patterns(prefix)
    )
    denylist: tuple[str, ...] = SHELL_DENYLIST
    sensitive: tuple[str, ...] = SHELL_SENSITIVE
    if autonomy == "unattended":
        allowlist += tuple(
            pattern
            for prefix in UNATTENDED_COMMAND_PREFIXES
            for pattern in command_prefix_patterns(prefix)
        )
        denylist = UNATTENDED_DENYLIST
        sensitive = UNATTENDED_SHELL_SENSITIVE
    return agents.PermissionPolicy(
        default="deny",
        rules=(
            agents.PermissionRule(
                tools=("skill.read",),
                decision="allow",
            ),
            agents.PermissionRule(
                tools=("file_system.read_file",),
                decision="allow",
                denylist=READ_DENYLIST,
            ),
            agents.PermissionRule(
                tools=("file_system.write_file", "file_system.edit"),
                decision="allow",
                denylist=WRITE_DENYLIST,
            ),
            agents.PermissionRule(
                tools=("file_system.bash",),
                decision="ask",
                allowlist=allowlist,
                denylist=denylist,
                sensitive=sensitive,
            ),
        ),
    )


MANUAL_AUTONOMY_INSTRUCTIONS = """
## Active autonomy profile: manual

- Stop for user approval before every external write, including `git push` and `gh pr create`.
- A permission prompt or denial is not a reason to retry, rephrase, or route around the call.
"""

UNATTENDED_AUTONOMY_INSTRUCTIONS = """
## Active autonomy profile: unattended

- You may push and open a draft PR without interactive approval only when the
  exact command is allowlisted for this profile.
- Before every external write, run every command listed under required
  verification commands successfully after the latest file change or commit.
  The guardrail blocks push and PR creation until all configured checks succeed.
  If no checks are configured, external writes remain blocked.
- Use `git push -u origin agent/<branch>` for the push and
  `gh pr create --draft --head agent/<branch>` for the PR. Reuse an existing
  branch or PR on a retry.
- If a command requires approval or is denied, stop and report it. Do not
  retry, rephrase, or use another route.
"""


def _configuration_instructions(
    repositories: tuple[str, ...],
    verification_commands: tuple[str, ...],
) -> str:
    repository_lines = "\n".join(
        f"- `{repository}`" for repository in repositories
    ) or "- None; GitHub repository access is disabled."
    verification_lines = "\n".join(
        f"- `{command}`" for command in verification_commands
    ) or "- None configured; unattended external writes are blocked."
    return (
        "## Active project configuration\n\n"
        "### Allowed repositories\n"
        f"{repository_lines}\n\n"
        "### Required verification commands\n"
        f"{verification_lines}\n"
    )


def load_instructions(
    autonomy: Autonomy = "manual",
    repositories: Iterable[str] | None = None,
    verification_commands: Iterable[str] | None = None,
) -> str:
    repos = (
        configured_repositories()
        if repositories is None
        else normalize_repositories(repositories)
    )
    checks = (
        configured_verification_commands()
        if verification_commands is None
        else normalize_verification_commands(verification_commands)
    )
    base = (
        resources.files("senior_coder_agent")
        .joinpath("instructions.md")
        .read_text(encoding="utf-8")
    )
    supplement = (
        MANUAL_AUTONOMY_INSTRUCTIONS
        if autonomy == "manual"
        else UNATTENDED_AUTONOMY_INSTRUCTIONS
    )
    configuration = _configuration_instructions(repos, checks)
    return f"{base.rstrip()}\n\n{supplement.strip()}\n\n{configuration}"


def configured_autonomy() -> Autonomy:
    value = os.getenv(AUTONOMY_ENV_VAR, "manual")
    if value == "manual":
        return "manual"
    if value == "unattended":
        return "unattended"
    raise ValueError(
        f"{AUTONOMY_ENV_VAR} must be 'manual' or 'unattended', got {value!r}"
    )


def load_skills() -> tuple[agents.LocalSkillBundle, ...]:
    return tuple(
        agents.LocalSkillBundle.from_directory(SKILLS_DIR / name)
        for name in SKILL_NAMES
    )


def git_identity() -> agents.pattern.sandbox_hook.GitIdentity:
    return agents.pattern.sandbox_hook.GitIdentity(
        name="Senior Coder Agent",
        email="senior-coder-agent@users.noreply.github.com",
    )


def create_sandbox(
    repositories: Iterable[str] | None = None,
) -> agents.MistralSandbox:
    repos = (
        configured_repositories()
        if repositories is None
        else normalize_repositories(repositories)
    )
    return agents.MistralSandbox(
        access="full",
        network=agents.Network.all(),
        header_bindings=(agents.GitHubBinding(repos=repos),) if repos else (),
        hooks=(git_identity(),),
        supports_background_processes=False,
        idle_timeout_seconds=300,
        default_exec_timeout_seconds=300,
    )


def create_local_sandbox() -> agents.LocalDockerSandbox:
    return agents.LocalDockerSandbox(
        image=agents.MistralSandbox().image,
        access="full",
        network=agents.Network.none(),
        hooks=(git_identity(),),
        supports_background_processes=False,
        default_exec_timeout_seconds=300,
    )


def build_agent(
    environment: agents.Sandbox | None = None,
    autonomy: Autonomy = "manual",
    repositories: Iterable[str] | None = None,
    verification_commands: Iterable[str] | None = None,
) -> agents.Agent:
    repos = (
        configured_repositories()
        if repositories is None
        else normalize_repositories(repositories)
    )
    checks = (
        configured_verification_commands()
        if verification_commands is None
        else normalize_verification_commands(verification_commands)
    )
    return agents.Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=f"Universal coding agent for operator-approved repositories ({autonomy}).",
        instructions=load_instructions(autonomy, repos, checks),
        reasoning_effort="high",
        temperature=0.1,
        max_iterations=60,
        environment=(
            environment
            if environment is not None
            else create_sandbox(repositories=repos)
        ),
        builtins=agents.Builtins(
            skills=True,
            subagents=False,
            programmatic_tool_calling=False,
            background_processes=False,
        ),
        permission_mode="auto",
        permission_policy=create_permission_policy(autonomy, repos, checks),
        connectors=(),
        skills=load_skills(),
        guardrails=(
            (VerificationGuard(required_commands=checks),)
            if autonomy == "unattended"
            else ()
        ),
        subagents=(),
    )


agent = build_agent(autonomy=configured_autonomy())
