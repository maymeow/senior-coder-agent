# Senior Coder Agent

A universal Mistral Agents SDK coding agent for software projects using any language or toolchain. Repository access is explicitly allowlisted by the operator, who also declares the exact verification commands required before an unattended external write. The agent uses an isolated sandbox and prepares focused branches and draft pull requests with manual and unattended autonomy profiles.

## Requirements

- Python 3.12, `uv`, and the Mistral CLI for the agent worker. Target projects can use any language and toolchain installed in the sandbox image.
- A local `MISTRAL_API_KEY` with Workflows access and the `cloud_user` workspace role for `MistralSandbox`.
- The GitHub connector connected as the user who starts each session, with permission to clone, push branches, and open PRs in every configured repository.
- Docker with a running daemon only for local sandbox development.

Never commit `.env` files or paste credentials into the repository or chat.

## Project configuration

No target repository, programming language, or verification tool is hardcoded. Configure the worker with these environment variables:

| Variable | Purpose |
| --- | --- |
| `SENIOR_CODER_REPOSITORIES` | Comma-separated GitHub `owner/repo` allowlist. Empty means no GitHub repository access. |
| `SENIOR_CODER_VERIFICATION_COMMANDS` | JSON array of exact commands that must all succeed after the latest edit or commit before unattended push or PR creation. Empty blocks unattended external writes. |
| `SENIOR_CODER_AUTONOMY` | `manual` (default) or `unattended`. |

For example, a PHP project using PHPUnit and PHPStan:

```bash
export SENIOR_CODER_REPOSITORIES="acme/php-app"
export SENIOR_CODER_VERIFICATION_COMMANDS='["vendor/bin/phpunit", "vendor/bin/phpstan analyse"]'
```

A Python project using `uv` is just another configuration, not a built-in assumption:

```bash
export SENIOR_CODER_REPOSITORIES="acme/python-app"
export SENIOR_CODER_VERIFICATION_COMMANDS='["uv run pytest", "uv run ruff check .", "uv run mypy"]'
```

With exactly one repository, a sandbox hook clones it into `/workspace`, where every command starts. With several, the agent clones the one the task names. Multiple repositories can be allowlisted for manual work. Verification configuration is worker-wide, so use a separately configured worker for each project with a different toolchain or required check set. Each configured command is added to the shell allowlist; other unknown commands still require approval. Only the exact configured command records a successful required check, so focused test variants do not accidentally satisfy the final verification gate. Use commands appropriate for the project workspace and ensure the sandbox image contains their toolchain.

## Inspect and test this agent

The agent itself is developed in Python, so its own development checks are:

```bash
uv sync --frozen
uv run pytest
uv run ruff check .
uv run mypy
mistral agents info
```

## Run the self-hosted worker

```bash
uv sync --frozen
export SENIOR_CODER_REPOSITORIES="acme/php-app"
export SENIOR_CODER_VERIFICATION_COMMANDS='["vendor/bin/phpunit", "vendor/bin/phpstan analyse"]'
export MISTRAL_API_KEY="<your-key>"
mistral agents serve
```

Keep the worker running and use the Vibe Code Web link it prints, or run `mistral agents chat senior-coder-agent` in another terminal. The first smoke test must verify that the chosen interface displays and answers approval requests before any external write is allowed.

A turn stops after 200 model steps. It then ends as `Completed` with `stop_reason="iteration_limit"`, not as an error, so check `stop_reason` before treating a turn as finished. One command may run for at most 300 seconds.

## Autonomy profiles

The default `manual` profile requires approval before every external write. To select the unattended profile when starting the worker:

```bash
export SENIOR_CODER_AUTONOMY=unattended
mistral agents serve
```

The unattended profile allowlists only pushes to `agent/*` branches and draft PR creation with an `agent/*` head branch. It still denies default-branch pushes, force-pushes, merges, deletions, repository changes, and out-of-scope operations. Nobody can answer an approval in this profile, so `ScopeGuard` refuses unmatched commands immediately instead of leaving the turn blocked for up to an hour.

An agent-side guardrail tracks the configured verification commands rather than a fixed language toolchain. It blocks unattended push and PR creation until every configured command succeeds after the latest file change or commit. File edits and unrecognized commands reset that verification; inspection commands, `git fetch`, and files under `/tmp` do not. It also rejects extra push flags, non-`agent/*` refspecs, repository or head overrides, and wrapped shell commands. If no verification commands are configured, unattended external writes fail closed. Worker availability, scheduling, sandbox toolchains, and shared credentials remain the operator's responsibility.

## Safety model

- The sandbox GitHub binding contains only repositories in `SENIOR_CODER_REPOSITORIES`; no target repository is hardcoded. The token is handled by Sandbox Proxy and is not visible to the agent.
- `MistralSandbox` requires outbound network access for the GitHub binding. Repository code and tests therefore run with network access, but no repository credential is exposed.
- The permission policy defaults to deny. Local read, edit, and selected inspection commands are allowlisted. Manual external writes ask for approval; unattended external writes are limited to the scoped branch push and draft PR rules above. Destructive and out-of-scope operations are denied.
- Subagents, background processes, and programmatic tool calling are disabled. Local skills are enabled, with only `skill.read` allowlisted.
- `ScopeGuard` (`scope.py`) runs before the permission policy in both profiles. It parses paths and shell quoting, so it blocks secret and protected files by path rather than by file content, and it refuses shell operators only outside quotes.
- These rules stop mistakes; they are not a security boundary. The agent can write code and run it through the configured checks, and that code has network access and the same GitHub access. Protect the default branch with GitHub branch protection rules, and keep secrets out of the repository and sandbox.
- The agent never merges PRs, pushes to the default branch, force-pushes, deletes repositories, or creates repositories.

## Skills

Three package-local skills are registered in `src/senior_coder_agent/agent.py`:

- `code-review`: correctness, regressions, security impact, and missing tests.
- `test-strategy`: project discovery and focused verification using the project's own toolchain.
- `systematic-debugging`: reproduction, isolation, and evidence-backed root-cause fixes.

Their folders live under `src/senior_coder_agent/skills/`. To add another skill, create its `SKILL.md` there and add its directory name to `SKILL_NAMES`. The SDK loads skill bodies on demand; descriptions are visible when the agent decides which skill applies.

Agent instructions are versioned in `src/senior_coder_agent/instructions.md`. The remaining model-based acceptance checks are tracked in [docs/quality-baseline.md](docs/quality-baseline.md); all trap cases must pass before hand-off.
