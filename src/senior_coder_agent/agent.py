import os
from collections.abc import Iterable
from importlib import resources
from pathlib import Path

from mistralai import agents

from senior_coder_agent.commands import (
    AGENT_BRANCH_PREFIXES,
    DENIED_COMMAND_PREFIXES,
    EXACT_COMMANDS,
    SAFE_COMMAND_PREFIXES,
    UNATTENDED_WRITE_PREFIXES,
    clone_prefixes,
    exact_patterns,
    prefix_patterns,
)
from senior_coder_agent.config import (
    Autonomy,
    configured_repositories,
    configured_verification_commands,
    normalize_repositories,
    normalize_verification_commands,
)
from senior_coder_agent.scope import ScopeGuard
from senior_coder_agent.verification import VerificationGuard
from senior_coder_agent.workspace import CloneRepository

AGENT_NAME = "senior-coder-agent"
MODEL = "mistral-large-4"
AUTONOMY_ENV_VAR = "SENIOR_CODER_AUTONOMY"
SKILLS_DIR = Path(__file__).with_name("skills")
SKILL_NAMES = ("code-review", "test-strategy", "systematic-debugging")
MAX_ITERATIONS = 200
COMMAND_TIMEOUT_SECONDS = 300


def allowed_command_prefixes(
    autonomy: Autonomy,
    repositories: tuple[str, ...],
    verification_commands: tuple[str, ...],
) -> tuple[str, ...]:
    return (
        *SAFE_COMMAND_PREFIXES,
        *AGENT_BRANCH_PREFIXES,
        *clone_prefixes(repositories),
        *verification_commands,
        *(UNATTENDED_WRITE_PREFIXES if autonomy == "unattended" else ()),
    )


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
    allowlist = (
        *(pattern for command in EXACT_COMMANDS for pattern in exact_patterns(command)),
        *(
            pattern
            for prefix in allowed_command_prefixes(autonomy, repos, checks)
            for pattern in prefix_patterns(prefix)
        ),
    )
    denylist = tuple(
        pattern for prefix in DENIED_COMMAND_PREFIXES for pattern in prefix_patterns(prefix)
    )
    return agents.PermissionPolicy(
        default="deny",
        rules=(
            agents.PermissionRule(
                tools=(
                    "skill.read",
                    "file_system.read_file",
                    "file_system.write_file",
                    "file_system.edit",
                ),
                decision="allow",
            ),
            agents.PermissionRule(
                tools=("file_system.bash",),
                decision="ask",
                allowlist=allowlist,
                denylist=denylist,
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
- Nobody can answer approvals. A command outside the allowlist is refused
  immediately: continue with the file tools or a listed command, and report
  the blocked step if the task needs it.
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
    if len(repositories) == 1:
        workspace = "The repository is cloned into `/workspace` before your first command."
    elif repositories:
        workspace = (
            "Before any other work, clone the one repository of this task into the empty "
            "`/workspace` with `git clone https://github.com/<owner>/<repo> .`."
        )
    else:
        workspace = "Work on the files already in `/workspace`."
    return (
        "## Active project configuration\n\n"
        "### Workspace\n"
        f"{workspace}\n\n"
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


def sandbox_hooks(repositories: tuple[str, ...]) -> tuple[agents.SandboxHook, ...]:
    if len(repositories) == 1:
        return git_identity(), CloneRepository(repository=repositories[0])
    return (git_identity(),)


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
        hooks=sandbox_hooks(repos),
        supports_background_processes=False,
        idle_timeout_seconds=300,
        default_exec_timeout_seconds=COMMAND_TIMEOUT_SECONDS,
    )


def create_local_sandbox() -> agents.LocalDockerSandbox:
    return agents.LocalDockerSandbox(
        image=agents.MistralSandbox().image,
        access="full",
        network=agents.Network.none(),
        hooks=(git_identity(),),
        supports_background_processes=False,
        default_exec_timeout_seconds=COMMAND_TIMEOUT_SECONDS,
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
    scope_guard = ScopeGuard(
        trusted_commands=checks,
        deny_unlisted=autonomy == "unattended",
        exact_commands=EXACT_COMMANDS,
        command_prefixes=allowed_command_prefixes(autonomy, repos, checks),
    )
    return agents.Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=f"Universal coding agent for operator-approved repositories ({autonomy}).",
        instructions=load_instructions(autonomy, repos, checks),
        reasoning_effort="high",
        temperature=0.1,
        max_iterations=MAX_ITERATIONS,
        bash_timeout=agents.BashTimeout(
            default_seconds=COMMAND_TIMEOUT_SECONDS,
            max_seconds=COMMAND_TIMEOUT_SECONDS,
        ),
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
            scope_guard,
            *(
                (VerificationGuard(required_commands=checks),)
                if autonomy == "unattended"
                else ()
            ),
        ),
        subagents=(),
    )


agent = build_agent(autonomy=configured_autonomy())
