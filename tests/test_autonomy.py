import pytest

from senior_coder_agent.agent import (
    AUTONOMY_ENV_VAR,
    build_agent,
    configured_autonomy,
    create_local_sandbox,
    load_instructions,
)

TEST_REPOSITORY = "acme/php-app"
TEST_CHECKS = ("vendor/bin/phpunit", "vendor/bin/phpstan analyse")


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


def test_unattended_instructions_use_configured_project_checks() -> None:
    instructions = load_instructions(
        "unattended",
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )
    normalized = " ".join(instructions.split())

    assert "all configured checks succeed" in normalized
    assert TEST_REPOSITORY in instructions
    assert all(command in instructions for command in TEST_CHECKS)
    assert "git push -u origin agent/<branch>" in instructions
    assert "gh pr create --draft --head agent/<branch>" in instructions
    assert "uv run" not in instructions


def test_unattended_agent_uses_selected_profile() -> None:
    unattended = build_agent(
        environment=create_local_sandbox(),
        autonomy="unattended",
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )
    assert unattended.instructions is not None
    assert "Active autonomy profile: unattended" in unattended.instructions
    assert unattended.permission_policy is not None
    assert unattended.permission_policy.default == "deny"
