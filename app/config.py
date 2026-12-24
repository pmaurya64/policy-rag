"""All settings come from environment variables or the .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def data_dir() -> Path:
    return Path(env("DATA_DIR", str(ROOT / "data")))


def policies_dir() -> Path:
    return data_dir() / "policies"


def index_path() -> Path:
    return data_dir() / "index.db"


def llm_provider() -> str:
    """gemini | anthropic | openai | none. 'auto' uses whichever key is set."""
    p = env("LLM_PROVIDER", "auto").lower()
    if p != "auto":
        return p
    for name, key in (("gemini", "GEMINI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")):
        if env(key):
            return name
    return "none"


def embed_provider() -> str:
    """gemini | local | none. 'auto' uses Gemini if its key is set, else keyword search only."""
    p = env("EMBED_PROVIDER", "auto").lower()
    if p != "auto":
        return p
    return "gemini" if env("GEMINI_API_KEY") else "none"


TOP_K = int(env("TOP_K", "10"))
MAX_UPLOAD_MB = int(env("MAX_UPLOAD_MB", "30"))
