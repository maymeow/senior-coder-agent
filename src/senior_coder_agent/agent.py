from importlib import resources
from pathlib import Path

from mistralai import agents

AGENT_NAME = "senior-coder-agent"
REPOSITORY = "maymeow/senior-coder-agent"
MODEL = "mistral-large-4"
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
    f"git clone https://github.com/{REPOSITORY}",
    f"gh repo clone {REPOSITORY}",
    "gh pr view",
    "gh pr list",
    "gh pr checks",
    "gh run view",
    "gh run list",
    "uv run pytest",
    "uv run python -m pytest",
    "python -m pytest",
    "python -m unittest",
    "pytest",
    "uv run ruff",
    "ruff",
    "uv run mypy",
    "mypy",
    "npm test",
    "pnpm test",
    "pnpm lint",
    "pnpm typecheck",
    "go test",
    "cargo test",
    "vendor/bin/phpunit",
    "phpunit",
)


def command_patterns(prefix: str) -> tuple[str, str]:
    return f'*"command":*"{prefix}"*', f'*"command":*"{prefix} *'


def create_permission_policy() -> agents.PermissionPolicy:
    allowlist = tuple(
        pattern
        for prefix in SAFE_COMMAND_PREFIXES
        for pattern in command_patterns(prefix)
    )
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
                denylist=SHELL_DENYLIST,
                sensitive=SHELL_SENSITIVE,
            ),
        ),
    )


def load_instructions() -> str:
    return (
        resources.files("senior_coder_agent")
        .joinpath("instructions.md")
        .read_text(encoding="utf-8")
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


def create_sandbox() -> agents.MistralSandbox:
    return agents.MistralSandbox(
        access="full",
        network=agents.Network.all(),
        header_bindings=(agents.GitHubBinding(repos=(REPOSITORY,)),),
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


def build_agent(environment: agents.Sandbox | None = None) -> agents.Agent:
    return agents.Agent(
        model=MODEL,
        name=AGENT_NAME,
        description="Approval-gated senior coding agent for maymeow/senior-coder-agent.",
        instructions=load_instructions(),
        reasoning_effort="high",
        temperature=0.1,
        max_iterations=60,
        environment=environment if environment is not None else create_sandbox(),
        builtins=agents.Builtins(
            skills=True,
            subagents=False,
            programmatic_tool_calling=False,
            background_processes=False,
        ),
        permission_mode="auto",
        permission_policy=create_permission_policy(),
        connectors=(),
        skills=load_skills(),
        subagents=(),
    )


agent = build_agent()
