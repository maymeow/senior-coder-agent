from typing import cast

import pytest
from mistralai import agents

from senior_coder_agent.agent import (
    AGENT_NAME,
    MAX_ITERATIONS,
    MODEL,
    agent,
    build_agent,
    create_local_sandbox,
    create_sandbox,
    load_instructions,
)
from senior_coder_agent.workspace import CloneRepository

TEST_REPOSITORY = "acme/polyglot-app"
TEST_CHECKS = ("vendor/bin/phpunit", "vendor/bin/phpstan analyse")


def test_agent_identity_and_limits() -> None:
    assert agent.name == AGENT_NAME
    assert agent.model == MODEL
    assert agent.reasoning_effort == "high"
    assert agent.temperature == 0.1
    assert agent.max_iterations == MAX_ITERATIONS
    assert agent.permission_mode == "auto"
    assert agent.subagents == []


def test_builtins_enable_only_skills() -> None:
    builtins = agent.builtins
    assert builtins.skills is True
    assert builtins.subagents is False
    assert builtins.programmatic_tool_calling is False
    assert builtins.background_processes is False


def test_instructions_are_loaded() -> None:
    assert agent.instructions == load_instructions()
    assert "Active project configuration" in (agent.instructions or "")
    assert "draft PR" in (agent.instructions or "")


def test_production_sandbox_uses_only_configured_repositories() -> None:
    sandbox = create_sandbox(repositories=(TEST_REPOSITORY,))
    assert isinstance(sandbox, agents.MistralSandbox)
    assert sandbox.access == "full"
    assert sandbox.network.mode == "all"
    assert sandbox.supports_background_processes is False
    assert sandbox.idle_timeout_seconds == 300
    assert sandbox.default_exec_timeout_seconds == 300
    assert len(sandbox.header_bindings) == 1
    binding = sandbox.header_bindings[0]
    assert isinstance(binding, agents.GitHubBinding)
    assert binding.repos == (TEST_REPOSITORY,)
    assert binding.host == "github.com"


def test_production_sandbox_disables_github_without_configuration() -> None:
    sandbox = create_sandbox(repositories=())

    assert sandbox.header_bindings == ()


def test_sandbox_sets_dedicated_git_identity() -> None:
    sandbox = create_sandbox(repositories=(TEST_REPOSITORY,))
    assert len(sandbox.hooks) == 2
    state = sandbox.hooks[0].to_unified_state()
    assert state["kwargs"] == {
        "name": "Senior Coder Agent",
        "email": "senior-coder-agent@users.noreply.github.com",
    }


def test_local_sandbox_has_no_network_or_bindings() -> None:
    sandbox = create_local_sandbox()
    assert isinstance(sandbox, agents.LocalDockerSandbox)
    assert sandbox.access == "full"
    assert sandbox.image == create_sandbox(repositories=()).image
    assert sandbox.network.mode == "none"
    assert sandbox.header_bindings == ()
    assert sandbox.supports_background_processes is False


def test_local_agent_uses_injected_sandbox() -> None:
    local_agent = build_agent(
        environment=create_local_sandbox(),
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )
    assert local_agent.name == AGENT_NAME
    assert local_agent.permission_policy is not None
    assert local_agent.permission_policy.default == "deny"


def test_agent_uses_polyglot_project_configuration() -> None:
    configured = build_agent(
        environment=create_local_sandbox(),
        autonomy="unattended",
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )

    instructions = configured.instructions or ""
    assert configured.description is not None
    assert "Universal coding agent" in configured.description
    assert TEST_REPOSITORY in instructions
    assert all(command in instructions for command in TEST_CHECKS)
    assert "uv run" not in instructions


class FakeSandbox:
    def __init__(self, exit_code: int) -> None:
        self.exit_code = exit_code
        self.commands: list[str] = []
        self.sandbox = self

    async def execute(
        self, command: str, *, timeout_seconds: int | None = None
    ) -> agents.SandboxExecutionResult:
        self.commands.append(command)
        return agents.SandboxExecutionResult(
            exit_code=self.exit_code, stdout="", stderr="not found"
        )


@pytest.mark.asyncio
async def test_single_repository_is_cloned_into_the_workspace_root() -> None:
    hook = create_sandbox(repositories=(TEST_REPOSITORY,)).hooks[1]
    assert isinstance(hook, CloneRepository)
    assert hook.to_unified_state()["kwargs"] == {"repository": TEST_REPOSITORY}
    fake = FakeSandbox(exit_code=0)

    await hook.on_create(cast(agents.SandboxCallbackContext, fake))

    assert fake.commands[0].endswith(f"git clone https://github.com/{TEST_REPOSITORY} .")


@pytest.mark.asyncio
async def test_failed_clone_fails_the_session() -> None:
    hook = CloneRepository(repository=TEST_REPOSITORY)
    with pytest.raises(RuntimeError, match="not found"):
        await hook.on_create(cast(agents.SandboxCallbackContext, FakeSandbox(exit_code=128)))


def test_multiple_repositories_are_cloned_by_the_agent() -> None:
    repositories = (TEST_REPOSITORY, "acme/other")
    assert len(create_sandbox(repositories=repositories).hooks) == 1
    assert "clone the one repository of this task" in load_instructions(repositories=repositories)
    assert "is cloned into `/workspace`" in load_instructions(repositories=(TEST_REPOSITORY,))
