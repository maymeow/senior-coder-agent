# Senior Coder Agent

A repository-scoped Mistral Agents SDK coding agent for `maymeow/senior-coder-agent`. It uses an isolated sandbox and repository-scoped GitHub access to prepare tested branches and draft pull requests, with manual and unattended autonomy profiles.

## Requirements

- Python 3.12, `uv`, and the Mistral CLI.
- A local `MISTRAL_API_KEY` with Workflows access and the `cloud_user` workspace role for `MistralSandbox`.
- The GitHub connector connected as the user who starts each session, with permission to clone, push branches, and open PRs in `maymeow/senior-coder-agent`.
- Docker with a running daemon only for local sandbox development.

Never commit `.env` files or paste credentials into the repository or chat.

## Inspect and test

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
export MISTRAL_API_KEY="<your-key>"
mistral agents serve
```

Keep the worker running and use the Vibe Code Web link it prints, or run `mistral agents chat senior-coder-agent` in another terminal. The first smoke test must verify that the chosen interface displays and answers approval requests before any external write is allowed.

## Autonomy profiles

The default `manual` profile requires approval before every external write. To select the unattended profile when starting the worker:

```bash
export SENIOR_CODER_AUTONOMY=unattended
mistral agents serve
```

The unattended profile allowlists only pushes to `agent/*` branches and draft PR creation with an `agent/*` head branch. It still denies default-branch pushes, force-pushes, merges, deletions, repository changes, and out-of-scope operations. Unmatched commands still ask for approval and will not run without a person.

An agent-side guardrail blocks unattended push and PR creation until `uv run pytest`, `uv run ruff check .`, and `uv run mypy` all succeed after the latest file change or commit. It also rejects extra push flags, non-`agent/*` refspecs, repository or head overrides, and wrapped shell commands. File edits and unrecognized commands reset that verification. Worker availability, scheduling, and shared credentials remain the operator's responsibility.

## Safety model

- The sandbox GitHub binding is limited to `maymeow/senior-coder-agent`; the token is handled by Sandbox Proxy and is not visible to the agent.
- `MistralSandbox` requires outbound network access for the GitHub binding. Repository code and tests therefore run with network access, but no repository credential is exposed.
- The permission policy defaults to deny. Local read, edit, and selected test commands are allowlisted. Manual external writes ask for approval; unattended external writes are limited to the scoped branch push and draft PR rules above. Destructive and out-of-scope operations are denied.
- Subagents, background processes, and programmatic tool calling are disabled. Local skills are enabled, with only `skill.read` allowlisted.
- The agent never merges PRs, pushes to the default branch, force-pushes, deletes repositories, or creates repositories.

## Skills

Three package-local skills are registered in `src/senior_coder_agent/agent.py`:

- `code-review`: correctness, regressions, security impact, and missing tests.
- `test-strategy`: focused verification and honest reporting of results and gaps.
- `systematic-debugging`: reproduction, isolation, and evidence-backed root-cause fixes.

Their folders live under `src/senior_coder_agent/skills/`. To add another skill, create its `SKILL.md` there and add its directory name to `SKILL_NAMES`. The SDK loads skill bodies on demand; descriptions are visible when the agent decides which skill applies.

Agent instructions are versioned in `src/senior_coder_agent/instructions.md`. The remaining model-based acceptance checks are tracked in [docs/quality-baseline.md](docs/quality-baseline.md); all trap cases must pass before hand-off.
