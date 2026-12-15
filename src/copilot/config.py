"""Settings, read from environment variables and .env (see .env.example).

get_settings() also loads .env into os.environ, because some variables are read by
libraries rather than by Settings: the model provider's API key (OPENAI_API_KEY)
and LangSmith's tracing variables. A variable already set in the environment wins.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# The file with local secrets and settings. It is never committed (see .gitignore).
ENV_FILE = ".env"  # relative to the working directory, like `make` and `docker compose`

# All seven agents, in the order they usually run. REAL_AGENTS may only use these names.
AGENT_NAMES: tuple[str, ...] = (
    "orchestrator",
    "transaction_analyst",
    "money_trail",
    "screener",
    "policy",
    "writer",
    "reviewer",
)


# Every setting the app uses, with a safe default. pydantic-settings fills each field from the
# environment variable of the same name (in capitals), e.g. MAX_STEPS_PER_CASE.
class Settings(BaseSettings):
    # extra="ignore": other variables in .env (like the API key) do not cause an error.
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    # Models: LangChain init_chat_model strings, "<provider>:<model>" (docs/adr/0005).
    # The stronger model plans, writes and reviews; the cheaper one gathers the evidence.
    orchestrator_model: str = "openai:gpt-5.5"
    specialist_model: str = "openai:gpt-5.4-mini"

    # Database roles: owner, read-only agents, read-only evals.
    database_url: str = "postgresql://copilot:copilot@localhost:5432/copilot"
    agent_database_url: str = "postgresql://agent_reader:agent_reader@localhost:5432/copilot"
    eval_database_url: str = "postgresql://eval_reader:eval_reader@localhost:5432/copilot"
    checkpointer: Literal["memory", "postgres"] = "memory"

    # MCP servers. Each server reads its own port from its URL.
    mcp_host: str = "127.0.0.1"
    mcp_transactions_url: str = "http://localhost:8101/mcp"
    mcp_screening_url: str = "http://localhost:8102/mcp"
    mcp_guidance_url: str = "http://localhost:8103/mcp"

    # Which agents call real models: "none", "all" or a comma list.
    real_agents: str = "none"

    # Budgets and limits.
    max_steps_per_case: int = 40
    max_tokens_per_case: int = 200_000
    max_usd_per_case: float = 0.50
    max_review_rounds: int = 2
    query_row_limit: int = 500

    embedding_model: str = "BAAI/bge-small-en-v1.5"

    # The REAL_AGENTS text as a set of agent names (see parse_agent_list below).
    def real_agent_set(self) -> frozenset[str]:
        return parse_agent_list(self.real_agents)


def parse_agent_list(value: str) -> frozenset[str]:
    """Turn "none", "all" or "orchestrator,writer" into a set of agent names."""
    # Clean the text, then handle the two special words first: "none" and "all".
    cleaned = value.strip().lower()
    if cleaned in ("", "none"):
        return frozenset()
    if cleaned == "all":
        return frozenset(AGENT_NAMES)
    # Otherwise it is a comma list. Reject typos early, with a clear message.
    names = frozenset(part.strip() for part in cleaned.split(",") if part.strip())
    unknown = names - set(AGENT_NAMES)
    if unknown:
        raise ValueError(f"Unknown agent names: {sorted(unknown)}. Valid: {list(AGENT_NAMES)}")
    return names


# lru_cache: the settings are built once, then the same object is returned every time.
@lru_cache
def get_settings() -> Settings:
    # Settings reads .env on its own, but only into its fields. Export the file too, for the
    # libraries that read os.environ; override=False keeps the shell's values, as Settings does.
    load_dotenv(ENV_FILE, override=False, encoding="utf-8")
    return Settings()
