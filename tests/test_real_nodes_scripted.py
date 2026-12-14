"""The real agent plumbing with a scripted model instead of an API: an agent loop that calls
an MCP tool through the bridge, returns typed output, and lands in the ledger.

When you change agents/base.py or agents/specialists.py, this tells you the wiring still holds.
"""

import asyncio
from datetime import datetime

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from mcp.server.mcpserver import MCPServer

from copilot.agents import specialists
from copilot.mcp_servers.common import READ_ONLY
from copilot.schemas import Alert
from copilot.tools.mcp_bridge import load_tools


# A fake chat model: instead of calling an API, it returns the next message from a list.
class ScriptedModel(GenericFakeChatModel):
    """Replays fixed messages. Tool binding is a no-op: the script already knows the calls."""

    def bind_tools(self, tools, **kwargs):
        return self


# A model message that asks to call one tool with the given arguments.
def tool_call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


# A tiny in-memory MCP server with one read-only tool that returns a fixed transaction.
def make_server() -> MCPServer:
    server = MCPServer("transactions-test")

    @server.tool(annotations=READ_ONLY)
    def get_transactions(account_id: str) -> dict:
        """Transactions for an account."""
        return {"transactions": [{"txn_id": 4242, "amount": 9900.0, "currency": "US Dollar"}]}

    return server


# The work order a specialist would get from the orchestrator (a SpecialistTask).
def task():
    alert = Alert(
        alert_id="T-9",
        account_id="011-8000A1B2C",
        window_start=datetime(2022, 9, 1),
        window_end=datetime(2022, 9, 2),
        reason="high_velocity",
    )
    return {"alert": alert, "ledger": [], "leads": [], "instruction": "Profile it.", "round": 1}


def test_specialist_runs_a_tool_and_returns_ledger_entries():
    # Load the tool through the REAL bridge, so allowlisting and wrapping are tested too.
    tools = asyncio.run(load_tools(make_server(), ["get_transactions"]))
    finding = {
        "claim": "One payment of 9,900 USD sits just under a 10,000 threshold.",
        "evidence": [{"kind": "transaction", "ref": "4242"}],
        "confidence": "medium",
    }
    # The script for the fake model, two turns:
    # 1) call the get_transactions tool;
    # 2) give the final answer. create_agent asks for structured output as a "tool" named after
    # the schema, so the answer is a call to "TransactionAnalysis".
    model = ScriptedModel(
        messages=iter(
            [
                tool_call("get_transactions", {"account_id": "011-8000A1B2C"}, "call-1"),
                tool_call(
                    "TransactionAnalysis",
                    {"findings": [finding], "leads": [{"account_id": "x-1", "why": "receiver"}]},
                    "call-2",
                ),
            ]
        )
    )
    # Build the REAL specialist node with the fake model, run it, and check the finding reached
    # the ledger with an ID, and the lead reached the state.
    node = specialists.make_node("transaction_analyst", model, tools)
    update = asyncio.run(node(task()))

    assert [entry.id for entry in update["ledger"]] == ["TXN-01"]
    assert update["ledger"][0].evidence[0].ref == "4242"
    assert update["leads"][0].account_id == "x-1"
    assert update["steps"] == 1
