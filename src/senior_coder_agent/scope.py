import re

from mistralai import agents

from senior_coder_agent.commands import (
    canonical,
    is_listed,
    program_option_problem,
    push_problem,
    shell_syntax_problem,
    tokens,
)
from senior_coder_agent.paths import is_protected_path, is_secret_path

_PATH_SEPARATORS = re.compile(r"[:=]")
_PATH_ARGUMENTS = {
    "file_system.read_file": "path",
    "file_system.write_file": "path",
    "file_system.edit": "file_path",
}


def _mentions_secret_path(argv: list[str]) -> bool:
    # A token with a space is prose, such as a commit message, not a path.
    return any(
        is_secret_path(part)
        for token in argv
        if not any(character.isspace() for character in token)
        for part in _PATH_SEPARATORS.split(token)
        if part
    )


class ScopeGuard(agents.Hook):
    """Refuse calls that are out of scope in every autonomy profile.

    Permission rules are globs over the whole JSON arguments, so they cannot tell a path from file
    content or a quoted character from a shell operator. This guardrail parses the arguments.
    """

    trusted_commands: tuple[str, ...] = ()
    deny_unlisted: bool = False
    exact_commands: tuple[str, ...] = ()
    command_prefixes: tuple[str, ...] = ()

    def command_problem(self, command: str) -> str | None:
        if canonical(command) in self.trusted_commands:
            return None
        syntax = shell_syntax_problem(command)
        if syntax is not None:
            return (
                f"it uses {syntax}. Run one simple command per call. Every command already starts "
                "in /workspace, so `cd` is not needed. For a multi-line commit message or PR body, "
                "write a file under /tmp and pass it with `-F` or `--body-file`"
            )
        argv = tokens(command)
        problem = push_problem(argv) or program_option_problem(argv)
        if problem is not None:
            return problem
        if _mentions_secret_path(argv):
            return "it names a secret file"
        if argv[:2] == ["git", "add"] and any(is_protected_path(path) for path in argv[2:]):
            return "it stages a protected file"
        if self.deny_unlisted and not is_listed(
            command, self.exact_commands, self.command_prefixes
        ):
            return (
                "it is not on the unattended allowlist and nobody can approve it. Use the file "
                "tools or a listed command, or report what is blocked"
            )
        return None

    def problem(self, tool_id: str, arguments: object) -> str | None:
        if not isinstance(arguments, dict):
            return None
        if tool_id == "file_system.bash":
            command = arguments.get("command")
            return self.command_problem(command) if isinstance(command, str) else None
        path = arguments.get(_PATH_ARGUMENTS.get(tool_id, ""))
        if not isinstance(path, str):
            return None
        if is_secret_path(path):
            return "it names a secret file"
        if tool_id != "file_system.read_file" and is_protected_path(path):
            return "it changes a protected file, which is outside the approved scope"
        return None

    async def pre_tool_call(
        self,
        ctx: agents.HookCallbackContext,
        call: agents.hook.PreToolCall,
    ) -> agents.HookDecision | None:
        problem = self.problem(call.tool_id, call.arguments)
        return None if problem is None else agents.skip(f"Call blocked: {problem}.")
