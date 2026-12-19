import shlex

from mistralai import agents

from senior_coder_agent.config import VERIFICATION_COMMANDS_ENV_VAR

UNATTENDED_COMMAND_PREFIXES = (
    "git push -u origin agent/",
    "git push --set-upstream origin agent/",
    "git push origin agent/",
    "gh pr create --draft --head agent/",
)

VERIFICATION_READ_ONLY_PREFIXES = (
    "pwd",
    "ls",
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
    required_commands: tuple[str, ...] = ()
    passed_commands: tuple[str, ...] = ()

    @property
    def checks_passed(self) -> bool:
        return bool(self.required_commands) and all(
            command in self.passed_commands for command in self.required_commands
        )

    def reset(self) -> None:
        self.passed_commands = ()

    def _record_check(self, command: str, succeeded: bool) -> bool:
        if command not in self.required_commands:
            return False
        if succeeded:
            if command not in self.passed_commands:
                self.passed_commands = (*self.passed_commands, command)
        else:
            self.passed_commands = tuple(
                passed for passed in self.passed_commands if passed != command
            )
        return True

    def blocked_message(self) -> str:
        if not self.required_commands:
            return (
                "Unattended external write blocked. Configure "
                f"{VERIFICATION_COMMANDS_ENV_VAR} with exact project verification commands."
            )
        commands = ", ".join(f"`{command}`" for command in self.required_commands)
        return (
            "Unattended external write blocked. After the latest change or commit, "
            f"run every configured check successfully: {commands}."
        )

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
            return agents.skip(self.blocked_message())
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
        if self._record_check(command, bash_succeeded(result)):
            return
        if not is_unattended_external_write(command) and not is_read_only_command(command):
            self.reset()
