"""Week 0: the LangGraph quickstart, rebuilt with the tool from week0_agent_loop.py.

The quickstart (https://docs.langchain.com/oss/python/langgraph/quickstart) builds a
calculator agent with the Graph API. This file follows the same steps and uses the same
names (llm_call, tool_node, should_continue), but with the account tool from your
hand-written loop. Read the two files side by side: the agent is the same, but here
LangGraph runs the loop for you.

    Your loop (week0_agent_loop.py)        This graph
    ------------------------------         ----------------------------------
    the `messages` list                    the state's `messages` key
    calling the model (step 5a)            the llm_call node
    "no tool calls? return" (5b)           should_continue -> END
    running the tools (5d)                 the tool_node node
    `for step in range(MAX_STEPS)`         the edge tool_node -> llm_call, and recursion_limit

Setup:  make setup (installs langchain-openai), and put OPENAI_API_KEY=... in .env
Run:    python learning/week0_langgraph_quickstart.py "Is account 011-8000A1B2C unusual?"
"""

from __future__ import annotations

import json
import operator
import os
import sys
from typing import Annotated, Literal, TypedDict

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain.tools import tool
from langgraph.graph import END, START, StateGraph

# Put OPENAI_API_KEY (and OPENAI_MODEL, if set) from .env into the environment.
load_dotenv()

# ---------------------------------------------------------------------------------------------
# Step 1. The tools and the model
# ---------------------------------------------------------------------------------------------

ACCOUNTS = {
    "011-8000A1B2C": {"txns_this_week": 48, "usual_txns_per_week": 6, "new_counterparties": 31},
    "001-80021C3D4": {"txns_this_week": 9, "usual_txns_per_week": 8, "new_counterparties": 0},
}


# @tool turns a plain function into a LangChain tool. The model is shown the function's name,
# its docstring and its typed arguments: the JSON Schema you wrote by hand in your loop's TOOLS.
@tool
def get_account_stats(account_id: str) -> dict:
    """Weekly activity for one account: transactions this week, the usual number of
    transactions per week, and how many counterparties are new.

    Args:
        account_id: Account ID, '<bank id>-<account number>'
    """
    return ACCOUNTS.get(account_id, {"error": f"unknown account {account_id}"})


tools = [get_account_stats]
# Name -> tool, so the tool node can find the tool the model asked for (TOOL_FUNCTIONS in the loop).
tools_by_name = {t.name: t for t in tools}

# init_chat_model takes "<provider>:<model>", the same strings this project's config uses.
# temperature=0 asks for the least random answers, as the quickstart and src/copilot/llm.py do.
model = init_chat_model(f"openai:{os.environ.get('OPENAI_MODEL', 'gpt-5.4-mini')}", temperature=0)
# bind_tools sends the tool descriptions along with every call to the model.
model_with_tools = model.bind_tools(tools)

SYSTEM_PROMPT = (
    "You are an anti-money-laundering analyst. Before you answer, look the account up with "
    "get_account_stats; never guess the numbers. Answer in two or three sentences."
)

# ---------------------------------------------------------------------------------------------
# Step 2. The state: what flows from node to node
# ---------------------------------------------------------------------------------------------


# Every node gets the state and returns only the keys it changes. A "reducer" decides how a
# change is merged in: Annotated[..., operator.add] means "append to the list", so nodes add
# messages instead of replacing the conversation. llm_calls has no reducer: the new value wins.
class MessagesState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    llm_calls: int


# ---------------------------------------------------------------------------------------------
# Step 3. The model node
# ---------------------------------------------------------------------------------------------


# Calls the model with the system prompt and the conversation so far. Its reply (an answer, or
# a request for tools) is appended to the messages by the reducer.
def llm_call(state: MessagesState) -> dict:
    reply = model_with_tools.invoke([SystemMessage(content=SYSTEM_PROMPT), *state["messages"]])
    return {"messages": [reply], "llm_calls": state.get("llm_calls", 0) + 1}


# ---------------------------------------------------------------------------------------------
# Step 4. The tool node
# ---------------------------------------------------------------------------------------------


# Runs every tool the last model reply asked for, and answers each with a ToolMessage that
# carries the call's id: the same matching you did with "tool_call_id" in your loop.
def tool_node(state: MessagesState) -> dict:
    results = []
    for call in state["messages"][-1].tool_calls:
        observation = tools_by_name[call["name"]].invoke(call["args"])
        # The model reads text, so the tool's dict is sent back as JSON.
        results.append(ToolMessage(content=json.dumps(observation), tool_call_id=call["id"]))
    return {"messages": results}


# ---------------------------------------------------------------------------------------------
# Step 5. The routing function: where to go after the model node
# ---------------------------------------------------------------------------------------------


# If the model asked for tools, run them; otherwise it has answered and the graph ends. This is
# the "no tool calls? return" check from your loop, moved into an edge. END is the name of the
# graph's built-in exit, the string "__end__".
def should_continue(state: MessagesState) -> Literal["tool_node", "__end__"]:
    if state["messages"][-1].tool_calls:
        return "tool_node"
    return END


# ---------------------------------------------------------------------------------------------
# Step 6. Build and compile the graph
# ---------------------------------------------------------------------------------------------

# Nodes are the steps; edges say what runs next. The edge back from tool_node to llm_call is
# what makes it a loop. compile() checks the wiring and returns something you can run.
builder = StateGraph(MessagesState)
builder.add_node("llm_call", llm_call)
builder.add_node("tool_node", tool_node)
builder.add_edge(START, "llm_call")
builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
builder.add_edge("tool_node", "llm_call")
agent = builder.compile()

# ---------------------------------------------------------------------------------------------
# Step 7 (tracing) is optional: set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env.
# Step 8. Run it
# ---------------------------------------------------------------------------------------------

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Is account 011-8000A1B2C unusual this week?"
    # recursion_limit is LangGraph's step budget, like MAX_STEPS in your loop: the run stops
    # with an error after this many node runs, so a model that never stops cannot loop forever.
    final = agent.invoke(
        {"messages": [HumanMessage(content=question)]}, config={"recursion_limit": 12}
    )
    # pretty_print shows each message with its type: Human, Ai (with any tool calls), Tool.
    for message in final["messages"]:
        message.pretty_print()
    print(f"\nModel calls: {final['llm_calls']}")
