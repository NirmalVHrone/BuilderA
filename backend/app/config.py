import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "app.db"
CHECKPOINT_DB_PATH = DATA_DIR / "checkpoints.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]

DEFAULT_MODELS = {
    "anthropic": os.getenv("ANTHROPIC_DEFAULT_MODEL", "claude-opus-5-5"),
    "openai": os.getenv("OPENAI_DEFAULT_MODEL", "gpt-5"),
}
DEFAULT_PROVIDER = os.getenv("DEFAULT_PROVIDER", "anthropic")

# Server-side refusal fallback for Claude models (routes a refused request to a fallback model).
ANTHROPIC_REFUSAL_FALLBACK = os.getenv("ANTHROPIC_REFUSAL_FALLBACK", "true").lower() == "true"
# Reasoning effort for Claude models: low | medium | high | xhigh | max
ANTHROPIC_EFFORT = os.getenv("ANTHROPIC_EFFORT", "medium")

MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "40"))

# Builder Assistant (chat that creates skills/agents/plugins). Blank = DEFAULT_PROVIDER / its default model,
# falling back to whichever provider has a key.
BUILDER_PROVIDER = os.getenv("BUILDER_PROVIDER", "")
BUILDER_MODEL = os.getenv("BUILDER_MODEL", "")
# Where the Builder Assistant writes plugin folders it creates (editable, shareable).
PLUGIN_WORKSPACE = Path(os.getenv("PLUGIN_WORKSPACE", BASE_DIR.parent / "my-plugins"))


def provider_status() -> dict:
    return {
        "anthropic": bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
    }


def builder_model() -> tuple[str, str]:
    """(provider, model) for the Builder Assistant: the configured provider, or any provider that has a key."""
    configured = BUILDER_PROVIDER or DEFAULT_PROVIDER
    status = provider_status()
    provider = configured if status.get(configured) else next((p for p, ok in status.items() if ok), configured)
    return provider, (BUILDER_MODEL if provider == configured else "")
