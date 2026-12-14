"""Shared helpers for the real (model-backed) agents."""

from __future__ import annotations

from collections.abc import Sequence
from importlib.resources import files

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from copilot.graph.ledger import render
from copilot.graph.state import InvestigationState, SpecialistTask


# importlib.resources finds the file inside the installed package, so this works from any
# working directory, and also inside the Docker image.
def load_prompt(name: str) -> str:
    """Read src/copilot/agents/prompts/<name>.md."""
    return files("copilot.agents.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")


# The one function every real agent uses to call a model. `[T: BaseModel]` is a type
# parameter (Python 3.12): whatever schema you pass in, you get an object of that type back.
async def run_structured[T: BaseModel](
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    system_prompt: str,
    user_message: str,
    schema: type[T],
    name: str,
) -> T:
    """Run one agent turn and return a validated Pydantic object.

    With tools: a LangChain agent loop (model -> tool calls -> model ...) that ends
    in a structured response. Without tools: a single structured call.
    """
    # With tools: create_agent builds a small loop. The model may call tools several times; when
    # it is finished, it must answer in the shape of `schema` (response_format).
    if tools:
        agent = create_agent(
            model,
            tools=list(tools),
            system_prompt=system_prompt,
            response_format=schema,
            name=name,
        )
        result = await agent.ainvoke({"messages": [{"role": "user", "content": user_message}]})
        return result["structured_response"]
    # Without tools: one model call that must return `schema`. No loop is needed.
    structured = model.with_structured_output(schema)
    return await structured.ainvoke([("system", system_prompt), ("human", user_message)])


# The render_* helpers turn state into the plain text the model reads as its user message.
# The alert as a few lines of text.
def render_alert(state: InvestigationState | SpecialistTask) -> str:
    alert = state["alert"]
    return (
        f"Alert {alert.alert_id}\n"
        f"Account: {alert.account_id}\n"
        f"Window: {alert.window_start.isoformat()} to {alert.window_end.isoformat()}\n"
        f"Rule that fired: {alert.reason}"
    )


# What a specialist sees: the alert, its instruction, the ledger so far and the open leads.
def render_task(task: SpecialistTask) -> str:
    leads = "\n".join(f"- {lead.account_id}: {lead.why}" for lead in task["leads"]) or "(none)"
    return (
        f"{render_alert(task)}\n\n"
        f"Your instruction from the orchestrator:\n{task['instruction']}\n\n"
        f"Evidence ledger so far:\n{render(task['ledger'])}\n\n"
        f"Leads from other agents:\n{leads}"
    )


# What the orchestrator, writer and reviewer see: the whole case so far.
def render_case(state: InvestigationState) -> str:
    gaps = "\n".join(f"- {gap}" for gap in state.get("gaps", [])) or "(none)"
    parts = [
        render_alert(state),
        f"Round: {state.get('round', 0)}  Steps used: {state.get('steps', 0)}",
        f"Evidence ledger:\n{render(state.get('ledger', []))}",
        f"Open gaps:\n{gaps}",
    ]
    # Add the current draft when there is one (the reviewer needs it, and so does a re-plan).
    if state.get("draft") is not None:
        parts.append(f"Current draft:\n{state['draft'].model_dump_json(indent=1)}")
    return "\n\n".join(parts)
