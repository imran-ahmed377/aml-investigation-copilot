"""Week 0: an agent loop by hand, with no framework.

An "agent" is a loop: send messages and tool definitions to the model; if it asks
for a tool, run the tool, send back the result, and go round again; stop when it
answers without asking for a tool, or when you hit a step limit.

Once you have written this yourself, you will know what LangGraph and
langchain's create_agent are doing for you in src/copilot.

It uses OpenAI's Chat Completions API. Its message shapes (an assistant message with
tool_calls, then one "tool" message per call) are the ones LangChain's AIMessage and
ToolMessage copy, so the traces you read in week 2 will look familiar.

Setup:  make setup (the openai SDK comes with langchain-openai); put OPENAI_API_KEY in .env
Run:    python learning/week0_agent_loop.py "Is account 011-8000A1B2C unusual this week?"
Model:  OPENAI_MODEL=<another model> python learning/week0_agent_loop.py
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from typing import Any

from dotenv import load_dotenv

# Put the variables in .env (OPENAI_API_KEY, OPENAI_MODEL) into the environment, where the
# OpenAI client looks for them. A variable already set in your shell wins.
load_dotenv()

# ---------------------------------------------------------------------------------------------
# 1. Settings
# ---------------------------------------------------------------------------------------------

# Any OpenAI chat model that can call tools. gpt-5.4-mini is small and cheap.
MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")

# The step budget. Without it, a model that keeps asking for tools would loop, and bill, forever.
MAX_STEPS = 6

SYSTEM_PROMPT = (
    "You are an anti-money-laundering analyst. Before you answer, look the account up with "
    "get_account_stats; never guess the numbers. Answer in two or three sentences."
)

# ---------------------------------------------------------------------------------------------
# 2. The tool: a fake data source, so you can focus on the loop
# ---------------------------------------------------------------------------------------------

ACCOUNTS = {
    "011-8000A1B2C": {"txns_this_week": 48, "usual_txns_per_week": 6, "new_counterparties": 31},
    "001-80021C3D4": {"txns_this_week": 9, "usual_txns_per_week": 8, "new_counterparties": 0},
}


def get_account_stats(account_id: str) -> dict:
    """The one tool the model may call."""
    return ACCOUNTS.get(account_id, {"error": f"unknown account {account_id}"})


# ---------------------------------------------------------------------------------------------
# 3. What the model is told about the tool
# ---------------------------------------------------------------------------------------------

# The model never sees the Python function, only this: a name, a description and a JSON Schema
# of the arguments. The description is a prompt, so write it for the model.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_account_stats",
            "description": (
                "Weekly activity for one account: transactions this week, the usual number "
                "of transactions per week, and how many counterparties are new."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "account_id": {
                        "type": "string",
                        "description": "Account ID, '<bank id>-<account number>'",
                    }
                },
                "required": ["account_id"],
                "additionalProperties": False,
            },
        },
    }
]

# Tool name -> Python function. The model asks for a tool by name; this turns the name into a call.
TOOL_FUNCTIONS: dict[str, Callable[..., Any]] = {"get_account_stats": get_account_stats}


# ---------------------------------------------------------------------------------------------
# 4. Running one tool call
# ---------------------------------------------------------------------------------------------


def run_tool(name: str, arguments: str) -> str:
    """Run the tool the model asked for and return the result as text for the model.

    A mistake goes back to the model as an error message instead of crashing the loop, so the
    model can correct itself: the same idea as ToolError in src/copilot/mcp_servers/common.py.
    """
    function = TOOL_FUNCTIONS.get(name)
    if function is None:
        return json.dumps({"error": f"there is no tool named {name}"})
    try:
        kwargs = json.loads(arguments)  # the model sends its arguments as a JSON string
        return json.dumps(function(**kwargs))
    except (json.JSONDecodeError, TypeError) as exc:
        return json.dumps({"error": f"bad arguments for {name}: {exc}"})


# ---------------------------------------------------------------------------------------------
# 5. The agent loop
# ---------------------------------------------------------------------------------------------


def run_agent(question: str) -> str:
    from openai import OpenAI  # installed by `make setup`, as part of langchain-openai

    client = OpenAI()  # reads OPENAI_API_KEY from the environment

    # The whole conversation. The API remembers nothing between calls: every call sends it all.
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    for step in range(MAX_STEPS):
        # 5a. Ask the model for its next move, offering it the tools.
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
        choice = response.choices[0]
        message = choice.message
        print(f"step {step}: finish_reason={choice.finish_reason}")

        # 5b. No tool calls means the model has answered: the normal way out of the loop.
        if not message.tool_calls:
            return message.content or f"(no answer; finish_reason={choice.finish_reason})"

        # 5c. Add the model's own turn to the history, tool requests included. Without it, the
        #     results below would answer requests the model cannot see it made.
        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                    for call in message.tool_calls
                ],
            }
        )

        # 5d. Run every requested tool (one turn can ask for several) and answer each with a
        #     "tool" message carrying the call's id, so the model can match result to request.
        for call in message.tool_calls:
            print(f"  -> {call.function.name}({call.function.arguments})")
            result = run_tool(call.function.name, call.function.arguments)
            print(f"  <- {result}")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

        # 5e. Go round again: the next call sends the history with the results in it.

    return "Stopped: step limit reached."


if __name__ == "__main__":
    print(run_agent(" ".join(sys.argv[1:]) or "Is account 011-8000A1B2C unusual this week?"))
