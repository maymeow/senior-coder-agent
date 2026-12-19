from typing import cast

import pytest
from mistralai import agents

from senior_coder_agent.agent import build_agent, create_local_sandbox
from senior_coder_agent.verification import VerificationGuard

CTX = cast(agents.HookCallbackContext, None)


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
    for command in ("uv run pytest", "uv run ruff check .", "uv run mypy"):
        await guard.post_tool_call(CTX, post_result(command))


@pytest.mark.asyncio
async def test_external_write_requires_all_checks() -> None:
    guard = VerificationGuard()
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
    guard = VerificationGuard()
    await guard.post_tool_call(CTX, post_result("uv run pytest", returncode=1))
    await guard.post_tool_call(CTX, post_result("uv run ruff check ."))
    await guard.post_tool_call(CTX, post_result("uv run mypy"))

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
async def test_file_edit_invalidates_checks() -> None:
    guard = VerificationGuard()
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
    guard = VerificationGuard()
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
    guard = VerificationGuard()
    await run_required_checks(guard)
    await guard.post_tool_call(CTX, post_result("git status --short"))

    assert await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    ) is None


@pytest.mark.asyncio
async def test_unrecognized_command_invalidates_checks() -> None:
    guard = VerificationGuard()
    await run_required_checks(guard)
    await guard.post_tool_call(CTX, post_result("python -c \"print('change')\""))

    decision = await guard.pre_tool_call(
        CTX,
        pre_call("git push -u origin agent/task"),
    )
    assert decision is not None
    assert decision.kind == "skip"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command",
    [
        "git push origin agent/task --receive-pack=evil",
        "git push origin agent/task:main",
        "sh -c \"git push -u origin agent/task\"",
        "gh pr create --draft --head agent/task --repo another/repository",
        "gh pr create --draft --head agent/task --head main",
        "gh pr create --head agent/task --title test",
    ],
)
async def test_unscoped_external_write_is_blocked_even_after_checks(
    command: str,
) -> None:
    guard = VerificationGuard()
    await run_required_checks(guard)

    decision = await guard.pre_tool_call(CTX, pre_call(command))

    assert decision is not None
    assert decision.kind == "skip"


def test_guardrail_is_only_added_to_unattended_profile() -> None:
    manual = build_agent(environment=create_local_sandbox())
    unattended = build_agent(
        environment=create_local_sandbox(),
        autonomy="unattended",
    )

    assert manual._bundle.harness is not None
    assert unattended._bundle.harness is not None
    assert manual._bundle.harness.guardrails == ()
    assert len(unattended._bundle.harness.guardrails) == 1
