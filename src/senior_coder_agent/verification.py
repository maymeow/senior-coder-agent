from mistralai import agents

from senior_coder_agent.commands import canonical, tokens
from senior_coder_agent.config import VERIFICATION_COMMANDS_ENV_VAR
from senior_coder_agent.paths import is_temporary_path

_READ_ONLY_PROGRAMS = {"pwd", "ls", "cat", "head", "tail", "wc", "rg", "grep"}
_READ_ONLY_SUBCOMMANDS = (
    ("git", "status"),
    ("git", "diff"),
    ("git", "log"),
    ("git", "show"),
    ("git", "ls-files"),
    ("git", "rev-parse"),
    ("git", "fetch"),
    ("git", "ls-remote"),
    ("git", "branch", "--show-current"),
    ("git", "remote", "-v"),
    ("gh", "pr", "view"),
    ("gh", "pr", "list"),
    ("gh", "pr", "checks"),
    ("gh", "run", "view"),
    ("gh", "run", "list"),
)


def _is_agent_branch(value: str) -> bool:
    return value.startswith("agent/") and len(value) > len("agent/") and ":" not in value


def _is_scoped_push(argv: list[str]) -> bool:
    if len(argv) == 4:
        return argv[:3] == ["git", "push", "origin"] and _is_agent_branch(argv[3])
    if len(argv) == 5:
        return (
            argv[:2] == ["git", "push"]
            and argv[2] in {"-u", "--set-upstream"}
            and argv[3] == "origin"
            and _is_agent_branch(argv[4])
        )
    return False


def _is_scoped_draft_pr(argv: list[str]) -> bool:
    if (
        len(argv) < 6
        or argv[:5] != ["gh", "pr", "create", "--draft", "--head"]
        or not _is_agent_branch(argv[5])
    ):
        return False
    return not any(
        option in {"--head", "--repo"}
        or option.startswith(("--head=", "--repo=", "-H", "-R"))
        for option in argv[6:]
    )


def is_unattended_external_write(command: str) -> bool:
    argv = tokens(canonical(command))
    return _is_scoped_push(argv) or _is_scoped_draft_pr(argv)


def is_external_write_command(command: str) -> bool:
    argv = tokens(command)
    return not argv or argv[:2] == ["git", "push"] or argv[:3] == ["gh", "pr", "create"]


def is_read_only_command(command: str) -> bool:
    argv = tokens(command)
    return bool(argv) and (
        argv[0] in _READ_ONLY_PROGRAMS
        or any(tuple(argv[: len(prefix)]) == prefix for prefix in _READ_ONLY_SUBCOMMANDS)
    )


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
            path = result.arguments.get("path", result.arguments.get("file_path"))
            if not (isinstance(path, str) and is_temporary_path(path)):
                self.reset()
            return
        if result.tool_id != "file_system.bash":
            return
        command = result.arguments.get("command")
        if not isinstance(command, str):
            self.reset()
            return
        if self._record_check(canonical(command), bash_succeeded(result)):
            return
        if not is_unattended_external_write(command) and not is_read_only_command(command):
            self.reset()
