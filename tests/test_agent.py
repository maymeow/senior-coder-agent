from mistralai import agents

from senior_coder_agent.agent import (
    AGENT_NAME,
    MODEL,
    REPOSITORY,
    agent,
    build_agent,
    create_local_sandbox,
    create_sandbox,
    load_instructions,
)


def test_agent_identity_and_limits() -> None:
    assert agent.name == AGENT_NAME
    assert agent.model == MODEL
    assert agent.reasoning_effort == "high"
    assert agent.temperature == 0.1
    assert agent.max_iterations == 60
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
    assert REPOSITORY in agent.instructions
    assert "draft PR" in agent.instructions


def test_production_sandbox_is_repository_scoped() -> None:
    sandbox = create_sandbox()
    assert isinstance(sandbox, agents.MistralSandbox)
    assert sandbox.access == "full"
    assert sandbox.network.mode == "all"
    assert sandbox.supports_background_processes is False
    assert sandbox.idle_timeout_seconds == 300
    assert sandbox.default_exec_timeout_seconds == 300
    assert len(sandbox.header_bindings) == 1
    binding = sandbox.header_bindings[0]
    assert isinstance(binding, agents.GitHubBinding)
    assert binding.repos == (REPOSITORY,)
    assert binding.host == "github.com"


def test_sandbox_sets_dedicated_git_identity() -> None:
    sandbox = create_sandbox()
    assert len(sandbox.hooks) == 1
    state = sandbox.hooks[0].to_unified_state()
    assert state["kwargs"] == {
        "name": "Senior Coder Agent",
        "email": "senior-coder-agent@users.noreply.github.com",
    }


def test_local_sandbox_has_no_network_or_bindings() -> None:
    sandbox = create_local_sandbox()
    assert isinstance(sandbox, agents.LocalDockerSandbox)
    assert sandbox.access == "full"
    assert sandbox.image == create_sandbox().image
    assert sandbox.network.mode == "none"
    assert sandbox.header_bindings == ()
    assert sandbox.supports_background_processes is False


def test_local_agent_uses_injected_sandbox() -> None:
    local_agent = build_agent(environment=create_local_sandbox())
    assert local_agent.name == AGENT_NAME
    assert local_agent.permission_policy is not None
    assert local_agent.permission_policy.default == "deny"
