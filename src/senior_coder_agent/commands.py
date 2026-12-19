import json
import re
import shlex
from collections.abc import Iterable

EXACT_COMMANDS = (
    "pwd",
    "git remote -v",
    "git branch --show-current",
    "git fetch",
)

SAFE_COMMAND_PREFIXES = (
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "rg",
    "grep",
    "git status",
    "git diff",
    "git log",
    "git show",
    "git ls-files",
    "git rev-parse",
    "git fetch origin",
    "git ls-remote origin",
    "git checkout -b",
    "git switch -c",
    "git add",
    "git commit",
    "gh pr view",
    "gh pr list",
    "gh pr checks",
    "gh run view",
    "gh run list",
)

AGENT_BRANCH_PREFIXES = (
    "git checkout agent/",
    "git switch agent/",
)

UNATTENDED_WRITE_PREFIXES = (
    "git push -u origin agent/",
    "git push --set-upstream origin agent/",
    "git push origin agent/",
    "gh pr create --draft --head agent/",
)

DENIED_COMMAND_PREFIXES = (
    "rm",
    "rmdir",
    "sudo",
    "git clean",
    "git reset",
    "git branch -d",
    "git branch -D",
    "git tag -d",
    "git add -A",
    "git add --all",
    "git add .",
    "gh pr merge",
    "gh pr close",
    "gh issue close",
    "gh issue delete",
    "gh repo create",
    "gh repo delete",
    "gh release delete",
    "uv add",
    "uv pip install",
    "pip install",
    "npm install",
    "pnpm add",
    "go get",
    "cargo add",
)

_MERGE_STDERR = re.compile(r"2>&1(?=\s|$)")
_FORCE_OR_DELETE = re.compile(r"-[A-Za-z]*[fd][A-Za-z]*")
_DANGEROUS_PUSH_OPTIONS = ("--force", "--mirror", "--all", "--delete", "--prune")
_DEFAULT_BRANCHES = {"main", "master"}
_OPTIONS_RUNNING_PROGRAMS = {
    "rg": ("--pre",),
    "git": ("--output", "--ext-diff", "--upload-pack", "--receive-pack", "--exec"),
}


def canonical(command: str) -> str:
    """Drop the surrounding spaces and the trailing ``2>&1`` that do not change what runs."""
    return command.strip().removesuffix(" 2>&1").rstrip()


def tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return []


def shell_syntax_problem(command: str) -> str | None:
    """Name the shell syntax that could run more than one simple command, outside quotes."""
    quote = ""
    index = 0
    while index < len(command):
        character = command[index]
        following = command[index + 1 : index + 2]
        if quote == "'":
            if character == "'":
                quote = ""
        elif character == "\\":
            if not quote and following in {"\n", "\r"}:
                return "a line break"
            index += 1
        elif character == "`" or (character == "$" and following == "("):
            return "command substitution"
        elif quote == '"':
            if character == '"':
                quote = ""
        elif character == "$" and following in {"'", '"'}:
            return "$-quoting"
        elif character in "'\"":
            quote = character
        elif character in "\n\r":
            return "a line break"
        elif character == "2" and _MERGE_STDERR.match(command, index):
            if index == 0 or command[index - 1].isspace():
                index += len("2>&1")
                continue
        elif character in ";|&<>()":
            return f"the shell operator {character!r}"
        index += 1
    return "an unterminated quote" if quote else None


def _long_option_matches(token: str, option: str) -> bool:
    # git accepts unique abbreviations such as --forc, and --force-with-lease is still a force.
    name = token.partition("=")[0]
    return len(name) > 3 and (option.startswith(name) or name.startswith(f"{option}-"))


def push_problem(argv: list[str]) -> str | None:
    if argv[:2] != ["git", "push"]:
        return None
    arguments = argv[2:]
    for argument in arguments:
        if _FORCE_OR_DELETE.fullmatch(argument) or any(
            _long_option_matches(argument, option) for option in _DANGEROUS_PUSH_OPTIONS
        ):
            return f"the push option {argument!r} is not allowed"
    positional = [argument for argument in arguments if not argument.startswith("-")]
    for refspec in positional[1:]:
        source, _, destination = refspec.rpartition(":")
        if refspec.startswith(("+", ":")) or (":" in refspec and not source):
            return f"the refspec {refspec!r} forces or deletes a remote branch"
        if destination.removeprefix("refs/heads/") in _DEFAULT_BRANCHES:
            return "pushing to the default branch is not allowed"
    return None


def program_option_problem(argv: list[str]) -> str | None:
    for option in _OPTIONS_RUNNING_PROGRAMS.get(argv[0] if argv else "", ()):
        for argument in argv[1:]:
            if argument == option or argument.startswith(f"{option}="):
                return f"the option {argument!r} is not allowed"
    return None


def clone_prefixes(repositories: Iterable[str]) -> tuple[str, ...]:
    return tuple(
        prefix
        for repository in repositories
        for prefix in (
            f"git clone https://github.com/{repository}",
            f"git clone https://github.com/{repository}.git",
            f"gh repo clone {repository}",
        )
    )


def _is_command_prefix(command: str, prefix: str) -> bool:
    if prefix.endswith("/"):
        return command.startswith(prefix)
    return command == prefix or command.startswith(f"{prefix} ")


def is_listed(command: str, exact: Iterable[str], prefixes: Iterable[str]) -> bool:
    return canonical(command) in exact or any(
        _is_command_prefix(command, prefix) for prefix in prefixes
    )


def _json_glob(text: str) -> str:
    encoded = json.dumps(text, ensure_ascii=False)[1:-1]
    return "".join(f"[{char}]" if char in "*?[" else char for char in encoded)


def exact_patterns(command: str) -> tuple[str, ...]:
    literal = _json_glob(command)
    return f'{{"command": "{literal}"*', f'{{"command": "{literal} 2>&1"*'


def prefix_patterns(prefix: str) -> tuple[str, ...]:
    """Globs that match ``prefix`` only at the start of the command argument."""
    literal = _json_glob(prefix)
    if prefix.endswith("/"):
        return (f'{{"command": "{literal}*',)
    return f'{{"command": "{literal}"*', f'{{"command": "{literal} *'
