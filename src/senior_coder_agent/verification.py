import shlex

from mistralai import agents

UNATTENDED_COMMAND_PREFIXES = (
    "git push -u origin agent/",
    "git push --set-upstream origin agent/",
    "git push origin agent/",
    "gh pr create --draft --head agent/",
)

VERIFICATION_READ_ONLY_PREFIXES = (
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
    "gh pr view",
    "gh pr list",
    "gh pr checks",
    "gh run view",
    "gh run list",
)


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


def _is_agent_branch(value: str) -> bool:
    return value.startswith("agent/") and len(value) > len("agent/") and ":" not in value


def _is_scoped_push(tokens: list[str]) -> bool:
    if len(tokens) == 4:
        return tokens[:3] == ["git", "push", "origin"] and _is_agent_branch(tokens[3])
    if len(tokens) == 5:
        return (
            tokens[:2] == ["git", "push"]
            and tokens[2] in {"-u", "--set-upstream"}
            and tokens[3] == "origin"
            and _is_agent_branch(tokens[4])
        )
    return False


def _is_scoped_draft_pr(tokens: list[str]) -> bool:
    if (
        len(tokens) < 6
        or tokens[:5] != ["gh", "pr", "create", "--draft", "--head"]
        or not _is_agent_branch(tokens[5])
    ):
        return False
    return not any(
        option in {"--head", "--repo", "-R"}
        or option.startswith(("--head=", "--repo="))
        for option in tokens[6:]
    )


def is_unattended_external_write(command: str) -> bool:
    tokens = _tokens(command)
    return _is_scoped_push(tokens) or _is_scoped_draft_pr(tokens)


def is_external_write_command(command: str) -> bool:
    return "git push" in command or "gh pr create" in command


def is_read_only_command(command: str) -> bool:
    return command.startswith(VERIFICATION_READ_ONLY_PREFIXES)


def bash_succeeded(result: agents.hook.PostToolCall) -> bool:
    output = result.tool_result.structured_content
    return (
        result.error is None
        and not result.tool_result.is_error
        and isinstance(output, dict)
        and output.get("returncode") == 0
    )


class VerificationGuard(agents.Hook):
    pytest_passed: bool = False
    ruff_passed: bool = False
    mypy_passed: bool = False

    @property
    def checks_passed(self) -> bool:
        return self.pytest_passed and self.ruff_passed and self.mypy_passed

    def reset(self) -> None:
        self.pytest_passed = False
        self.ruff_passed = False
        self.mypy_passed = False

    async def pre_tool_call(
        self,
        ctx: agents.HookCallbackContext,
        call: agents.hook.PreToolCall,
    ) -> agents.HookDecision | None:
        command = call.arguments.get("command")
        if (
            call.tool_id != "file_system.bash"
            or not isinstance(command, str)
            or not is_external_write_command(command)
        ):
            return None
        if not is_unattended_external_write(command):
            return agents.skip(
                "Unattended external write blocked. Use only the scoped agent/* push "
                "and draft PR command forms; no overrides or additional push flags."
            )
        if not self.checks_passed:
            return agents.skip(
                "Unattended external write blocked. After the latest change or commit, "
                "run `uv run pytest`, `uv run ruff check .`, and `uv run mypy` successfully."
            )
        return None

    async def post_tool_call(
        self,
        ctx: agents.HookCallbackContext,
        result: agents.hook.PostToolCall,
    ) -> None:
        if result.tool_id in {"file_system.write_file", "file_system.edit"}:
            self.reset()
            return
        if result.tool_id != "file_system.bash":
            return
        command = result.arguments.get("command")
        if not isinstance(command, str):
            self.reset()
            return
        succeeded = bash_succeeded(result)
        if command == "uv run pytest":
            self.pytest_passed = succeeded
            return
        if command == "uv run ruff check .":
            self.ruff_passed = succeeded
            return
        if command == "uv run mypy":
            self.mypy_passed = succeeded
            return
        if not is_unattended_external_write(command) and not is_read_only_command(command):
            self.reset()
