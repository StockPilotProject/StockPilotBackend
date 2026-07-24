import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

# --- LLM Provider ---
# Swap this one import + instantiation to change providers.
# All agents receive `llm` as an injected parameter — never import here directly.
#
# To switch back to Claude:
#   from langchain_anthropic import ChatAnthropic
#   LLM = ChatAnthropic(model=os.getenv("LLM_MODEL", "claude-sonnet-4-6"), api_key=os.getenv("ANTHROPIC_API_KEY"), temperature=0.2)
LLM = ChatGoogleGenerativeAI(
    model=os.getenv("LLM_MODEL", "gemini-1.5-flash"),
    google_api_key=os.getenv("GOOGLE_API_KEY"),
    temperature=0.2,
)

# --- App Settings ---
APP_NAME = "StockPilot"
DB_PATH = os.getenv("DB_PATH", "stockchat.db")

# --- Personal, account-gated options-insights feature ---
# See docs/trades-execution-design.md. Invisible/inert for every other user_id.
TRADES_ENABLED_USER_ID = os.getenv("TRADES_ENABLED_USER_ID", "")


def is_trades_user(user_id: str) -> bool:
    return bool(TRADES_ENABLED_USER_ID) and user_id == TRADES_ENABLED_USER_ID
