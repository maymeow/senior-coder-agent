from mistralai import agents

CLONE_TIMEOUT_SECONDS = 240


class CloneRepository(agents.SandboxHook):
    """Clone the repository into the workspace itself, where every model command starts."""

    def __init__(self, *, repository: str) -> None:
        super().__init__()
        self._repository = repository

    async def on_create(self, ctx: agents.SandboxCallbackContext) -> None:
        result = await ctx.sandbox.execute(
            f"test -d .git || git clone https://github.com/{self._repository} .",
            timeout_seconds=CLONE_TIMEOUT_SECONDS,
        )
        if result.exit_code != 0:
            raise RuntimeError(
                f"Cannot clone {self._repository} (exit code {result.exit_code}): "
                f"{result.stderr.strip()[:500]}"
            )
