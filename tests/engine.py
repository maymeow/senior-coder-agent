"""Run the configured agent through the SDK's own engine with a scripted model."""

from typing import Literal

from mistralai import agents

from senior_coder_agent.agent import build_agent
from senior_coder_agent.config import Autonomy

type Outcome = Literal["run", "ask", "deny", "guard"]

REPOSITORY = "acme/polyglot-app"


def bash(command: str) -> agents.testing.ToolCallStep:
    return agents.testing.call("bash", command=command)


def write(path: str, content: str = "x") -> agents.testing.ToolCallStep:
    return agents.testing.call("write_file", path=path, content=content)


def _outcome(entry: agents.ToolResultEntry) -> Outcome:
    text = repr(entry)
    if "Call blocked:" in text or "external write blocked" in text:
        return "guard"
    if "denied by permission policy" in text:
        return "deny"
    return "ask" if "Nobody approved it" in text else "run"


async def outcomes(
    *steps: agents.testing.ToolCallStep,
    autonomy: Autonomy = "manual",
    checks: tuple[str, ...] = ("true",),
) -> list[Outcome]:
    """Return what the engine did with each call; every approval is answered with a denial."""
    results: dict[str, agents.ToolResultEntry] = {}

    def on_approval(
        ctx: agents.ApprovalCallbackContext, request: agents.ApprovalRequest
    ) -> agents.DenyApproval:
        return agents.DenyApproval(reason="Nobody approved it")

    def on_event(event: agents.Event) -> None:
        if isinstance(event, agents.EntryCompleted) and isinstance(
            event.entry, agents.ToolResultEntry
        ):
            results[event.entry.tool_call_id] = event.entry

    configured = build_agent(
        environment=agents.BashkitSandbox(),
        autonomy=autonomy,
        repositories=(REPOSITORY,),
        verification_commands=checks,
    )
    model = agents.testing.ScriptedModel([*steps, agents.testing.reply("done")])
    await configured.override(model=model).run(
        "go", on_approval=on_approval, on_event=on_event, timeout=60
    )
    model.assert_consumed()
    assert len(results) == len(steps)
    return [_outcome(entry) for entry in results.values()]
