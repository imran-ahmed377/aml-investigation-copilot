"""Week 0: write an agent loop by hand, with no framework. Left unfinished on purpose.

An "agent" is a loop: send messages and tool definitions to the model; if it asks
for a tool, run the tool, send back the result, and go round again; stop when it
answers without asking for a tool, or when you hit a step limit.

Once you have written this yourself, you will know what LangGraph and
langchain's create_agent are doing for you in src/copilot.

Setup:  pip install anthropic   and set ANTHROPIC_API_KEY
Run:    python learning/week0_agent_loop.py "Is account 011-8000A1B2C unusual this week?"
"""

from __future__ import annotations

import json
import sys

MODEL = "claude-haiku-5-5"
MAX_STEPS = 6

# A fake data source so you can focus on the loop.
ACCOUNTS = {
    "011-8000A1B2C": {"txns_this_week": 48, "usual_txns_per_week": 6, "new_counterparties": 31},
    "001-80021C3D4": {"txns_this_week": 9, "usual_txns_per_week": 8, "new_counterparties": 0},
}


def get_account_stats(account_id: str) -> dict:
    """The one tool the model may call."""
    return ACCOUNTS.get(account_id, {"error": f"unknown account {account_id}"})


TOOLS = [
    {
        "name": "get_account_stats",
        "description": "Weekly activity statistics for one account.",
        "input_schema": {
            "type": "object",
            "properties": {"account_id": {"type": "string"}},
            "required": ["account_id"],
        },
    }
]


def run_agent(question: str) -> str:
    import anthropic  # not a project dependency; install it for this exercise

    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": question}]

    for step in range(MAX_STEPS):
        response = client.messages.create(
            model=MODEL, max_tokens=1024, tools=TOOLS, messages=messages
        )
        print(f"step {step}: stop_reason={response.stop_reason}")

        # TODO 1: if response.stop_reason is not "tool_use", return the text blocks joined.

        # TODO 2: append the assistant turn to `messages` (role "assistant",
        #         content=response.content), so the model sees its own tool request.

        # TODO 3: for each block with block.type == "tool_use", call get_account_stats
        #         with block.input, and build a tool_result block:
        #         {"type": "tool_result", "tool_use_id": block.id,
        #          "content": json.dumps(result)}

        # TODO 4: append one user turn holding all the tool_result blocks, then loop.

        raise NotImplementedError("Finish TODOs 1 to 4")

    return "Stopped: step limit reached."


if __name__ == "__main__":
    print(run_agent(" ".join(sys.argv[1:]) or "Is account 011-8000A1B2C unusual this week?"))
    print(json.dumps({"exercise": "done"}))
