from typing import cast

import pytest
from mistralai import agents

from senior_coder_agent.agent import build_agent, create_local_sandbox
from senior_coder_agent.config import VERIFICATION_COMMANDS_ENV_VAR
from senior_coder_agent.scope import ScopeGuard
from senior_coder_agent.verification import VerificationGuard
from tests.engine import bash, outcomes, write

CTX = cast(agents.HookCallbackContext, None)
TEST_REPOSITORY = "acme/php-app"
TEST_CHECKS = ("vendor/bin/phpunit", "vendor/bin/phpstan analyse")


def pre_call(command: str) -> agents.hook.PreToolCall:
    return agents.hook.PreToolCall(
        turn_id="turn",
        tool_name="bash",
        tool_id="file_system.bash",
        tool_call_id="call",
        arguments={"command": command},
    )


def post_result(
    command: str,
    returncode: int = 0,
    tool_id: str = "file_system.bash",
) -> agents.hook.PostToolCall:
    return agents.hook.PostToolCall(
        turn_id="turn",
        tool_name=tool_id.rsplit(".", maxsplit=1)[-1],
        tool_id=tool_id,
        tool_call_id="call",
        arguments={"command": command},
        tool_result=agents.ToolResult(
            structured_content={"returncode": returncode},
        ),
    )


async def run_required_checks(guard: VerificationGuard) -> None:
    for command in guard.required_commands:
        await guard.post_tool_call(CTX, post_result(command))


@pytest.mark.asyncio
async def test_external_write_requires_all_configured_checks() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    call = pre_call("git push -u origin agent/task")
    decision = await guard.pre_tool_call(CTX, call)
    assert decision is not None
    assert decision.kind == "skip"

    await run_required_checks(guard)

    assert await guard.pre_tool_call(CTX, call) is None
    for command in (
        "git push --set-upstream origin agent/task",
        "git push origin agent/task",
        "gh pr create --draft --head agent/task --base main --title test",
        "gh pr create --draft --head agent/task --title test --body-file /tmp/pr.md",
    ):
        assert await guard.pre_tool_call(CTX, pre_call(command)) is None


@pytest.mark.asyncio
async def test_failed_check_blocks_external_write() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await guard.post_tool_call(CTX, post_result(TEST_CHECKS[0], returncode=1))
    await guard.post_tool_call(CTX, post_result(TEST_CHECKS[1]))

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
async def test_file_edit_invalidates_checks() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await run_required_checks(guard)
    await guard.post_tool_call(
        CTX,
        post_result("ignored", tool_id="file_system.write_file"),
    )

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
async def test_commit_invalidates_checks() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await run_required_checks(guard)
    await guard.post_tool_call(CTX, post_result("git commit -m change"))

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
async def test_read_only_command_preserves_checks() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await run_required_checks(guard)
    await guard.post_tool_call(CTX, post_result("git status --short"))

    assert await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    ) is None


@pytest.mark.asyncio
async def test_unrecognized_command_invalidates_checks() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await run_required_checks(guard)
    await guard.post_tool_call(CTX, post_result("php -r \"echo 'change';\""))

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
async def test_focused_variant_does_not_satisfy_exact_check() -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await guard.post_tool_call(CTX, post_result(TEST_CHECKS[0]))
    await guard.post_tool_call(
        CTX,
        post_result(f"{TEST_CHECKS[0]} --filter FocusedTest"),
    )

    assert not guard.checks_passed
    assert guard.passed_commands == ()


@pytest.mark.asyncio
async def test_no_configured_checks_fail_closed() -> None:
    guard = VerificationGuard()

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )

    assert decision is not None
    assert decision.kind == "skip"
    assert VERIFICATION_COMMANDS_ENV_VAR in (decision.message or "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command",
    [
        "git push origin agent/task --receive-pack=evil",
        "git push origin agent/task:main",
        "gh pr create --draft --head agent/task --repo another/repository",
        "gh pr create --draft --head agent/task --head main",
        "gh pr create --draft --head agent/task -H main",
        "gh pr create --draft --head agent/task -Rother/repo",
        "gh pr create --head agent/task --title test",
    ],
)
async def test_unscoped_external_write_is_blocked_even_after_checks(
    command: str,
) -> None:
    guard = VerificationGuard(required_commands=TEST_CHECKS)
    await run_required_checks(guard)

    decision = await guard.pre_tool_call(CTX, pre_call(command))

    assert decision is not None
    assert decision.kind == "skip"


def test_guardrail_state_roundtrip_preserves_project_configuration() -> None:
    guard = VerificationGuard(
        required_commands=TEST_CHECKS,
        passed_commands=(TEST_CHECKS[0],),
    )

    restored = VerificationGuard.model_validate(guard.model_dump())

    assert restored.required_commands == TEST_CHECKS
    assert restored.passed_commands == (TEST_CHECKS[0],)
    assert not restored.checks_passed


def test_guardrail_is_only_added_to_unattended_profile() -> None:
    manual = build_agent(
        environment=create_local_sandbox(),
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )
    unattended = build_agent(
        environment=create_local_sandbox(),
        autonomy="unattended",
        repositories=(TEST_REPOSITORY,),
        verification_commands=TEST_CHECKS,
    )

    assert manual._bundle.harness is not None
    assert unattended._bundle.harness is not None
    assert [type(guard) for guard in manual._bundle.harness.guardrails] == [ScopeGuard]
    scope, guard = unattended._bundle.harness.guardrails
    assert isinstance(scope, ScopeGuard)
    assert scope.deny_unlisted
    assert isinstance(guard, VerificationGuard)
    assert guard.required_commands == TEST_CHECKS


@pytest.mark.asyncio
async def test_engine_keeps_checks_through_inspection_and_pr_body() -> None:
    assert await outcomes(
        bash("true"),
        bash("git fetch origin"),
        write("/tmp/pr.md"),
        bash('grep -r "git push" .'),
        bash("git push -u origin agent/fix-domain"),
        bash("gh pr create --draft --head agent/fix-domain --title t --body-file /tmp/pr.md"),
        autonomy="unattended",
    ) == ["run"] * 6


@pytest.mark.asyncio
async def test_engine_blocks_push_after_a_later_edit_or_failed_check() -> None:
    push = bash("git push -u origin agent/task")
    edited = await outcomes(bash("true"), write("a.py"), push, autonomy="unattended")
    failed = await outcomes(bash("false"), push, autonomy="unattended", checks=("false",))
    assert edited == ["run", "run", "guard"]
    assert failed == ["run", "guard"]
