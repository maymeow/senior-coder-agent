import pytest

from senior_coder_agent.agent import (
    AUTONOMY_ENV_VAR,
    build_agent,
    configured_autonomy,
    create_local_sandbox,
    load_instructions,
)


def test_default_autonomy_is_manual(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(AUTONOMY_ENV_VAR, raising=False)
    assert configured_autonomy() == "manual"
    assert "Active autonomy profile: manual" in load_instructions()


def test_unattended_autonomy_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(AUTONOMY_ENV_VAR, "unattended")
    assert configured_autonomy() == "unattended"
    assert "Active autonomy profile: unattended" in load_instructions("unattended")


def test_invalid_autonomy_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AUTONOMY_ENV_VAR, "invalid")
    with pytest.raises(ValueError, match=AUTONOMY_ENV_VAR):
        configured_autonomy()


def test_manual_instructions_require_approval() -> None:
    instructions = load_instructions("manual")
    assert "Stop for user approval before every external write" in instructions


def test_unattended_instructions_require_successful_checks() -> None:
    instructions = load_instructions("unattended")
    normalized = " ".join(instructions.split())
    assert "The guardrail blocks push and PR creation until all three succeed" in normalized
    assert "git push -u origin agent/<branch>" in instructions
    assert "gh pr create --draft --head agent/<branch>" in instructions


def test_unattended_agent_uses_selected_profile() -> None:
    unattended = build_agent(
        environment=create_local_sandbox(),
        autonomy="unattended",
    )
    assert unattended.instructions is not None
    assert "Active autonomy profile: unattended" in unattended.instructions
    assert unattended.permission_policy is not None
    assert unattended.permission_policy.default == "deny"
