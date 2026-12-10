"""Pluggable chat-model factory (Anthropic Claude or OpenAI)."""

from fastapi import HTTPException
from langchain_core.language_models import BaseChatModel

from ..config import ANTHROPIC_EFFORT, ANTHROPIC_REFUSAL_FALLBACK, DEFAULT_MODELS, provider_status

# Claude models that support server-side refusal fallbacks.
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


def get_chat_model(provider: str, model: str | None = None) -> BaseChatModel:
    provider = provider or "anthropic"
    model = model or DEFAULT_MODELS.get(provider, "")
    if not provider_status().get(provider):
        raise HTTPException(
            status_code=400,
            detail=f"No API key configured for provider '{provider}'. Add it to backend/.env and restart.",
        )

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        kwargs: dict = {
            "model": model,
            "max_tokens": 32000,
            "streaming": True,
            "output_config": {"effort": ANTHROPIC_EFFORT},
        }
        if ANTHROPIC_REFUSAL_FALLBACK and model in _FALLBACK_MODELS:
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["model_kwargs"] = {"fallbacks": "default"}
        return ChatAnthropic(**kwargs)

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model, streaming=True)

    raise HTTPException(status_code=400, detail=f"Unknown provider '{provider}'")


# ---------------------------------------------------------------- connectivity check

import os
import time
from urllib.parse import urlparse

import httpx

_CHECK_TTL = 60  # seconds
_check_cache: dict[str, tuple[float, dict]] = {}


def _endpoint(provider: str) -> tuple[str, dict]:
    if provider == "anthropic":
        base = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
        headers = {"anthropic-version": "2023-06-01"}
        if os.getenv("ANTHROPIC_API_KEY"):
            headers["x-api-key"] = os.environ["ANTHROPIC_API_KEY"]
        elif os.getenv("ANTHROPIC_AUTH_TOKEN"):
            headers["Authorization"] = f"Bearer {os.environ['ANTHROPIC_AUTH_TOKEN']}"
        return f"{base}/v1/models?limit=1000", headers
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    return f"{base}/models", {"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"}


def check_provider(provider: str, force: bool = False) -> dict:
    """Can we actually reach the provider with the configured key? Cached for a minute.

    Returns {configured, reachable, error, model, model_available}."""
    model = DEFAULT_MODELS.get(provider, "")
    if not provider_status().get(provider):
        return {"configured": False, "reachable": False, "error": "No API key configured", "model": model, "model_available": None}
    cached = _check_cache.get(provider)
    if cached and not force and time.time() - cached[0] < _CHECK_TTL:
        return cached[1]
    url, headers = _endpoint(provider)
    host = urlparse(url).netloc
    result = {"configured": True, "reachable": False, "error": "", "model": model, "model_available": None}
    try:
        resp = httpx.get(url, headers=headers, timeout=10, follow_redirects=False)
        ctype = resp.headers.get("content-type", "")
        body = resp.text[:3000]
        if resp.is_redirect or "text/html" in ctype or "<!DOCTYPE html" in body[:200]:
            gateway = "Cloudflare Gateway" if "Cloudflare Gateway" in body or "cloudflare" in resp.headers.get("location", "") else "a network filter"
            result["error"] = (f"Your network blocks {host} ({gateway}). Ask IT to allow it, use a provider your network "
                               f"allows, or set {'OPENAI_BASE_URL' if provider == 'openai' else 'ANTHROPIC_BASE_URL'} to an approved endpoint.")
        elif resp.status_code in (401, 403):
            result["error"] = f"{host} rejected the API key (HTTP {resp.status_code}). Check the key in backend/.env."
        elif resp.status_code >= 400:
            result["error"] = f"{host} returned HTTP {resp.status_code}: {body[:200]}"
        else:
            result["reachable"] = True
            try:
                ids = {m.get("id") for m in resp.json().get("data", [])}
                if ids:
                    result["model_available"] = model in ids
                    if model not in ids:
                        result["error"] = f"Default model '{model}' is not available for this key. Set {provider.upper()}_DEFAULT_MODEL in backend/.env."
            except ValueError:
                pass
    except httpx.HTTPError as exc:
        result["error"] = f"Could not connect to {host}: {exc}"
    _check_cache[provider] = (time.time(), result)
    return result


def usable(provider: str) -> bool:
    c = check_provider(provider)
    return c["reachable"]


_OPAQUE = ("No generations found in stream", "Unexpected response type", "<!DOCTYPE", "Blocked by", "Connection error", "ConnectError")


def describe_model_error(exc: BaseException, provider: str) -> str:
    """Turn opaque SDK/LangChain failures into a message that says what is actually wrong."""
    msg = str(exc) or type(exc).__name__
    if type(exc).__name__ == "GraphRecursionError":
        from ..config import MAX_AGENT_STEPS

        return (f"The agent stopped after {MAX_AGENT_STEPS} steps without finishing (it kept calling tools). "
                "Try a more specific request, give it clearer instructions, set a tool-call limit in its guardrails, or raise MAX_AGENT_STEPS.")
    if any(s in msg for s in _OPAQUE) or "connect" in type(exc).__name__.lower():
        check = check_provider(provider, force=True)
        if check["error"]:
            return f"{ {'openai': 'OpenAI', 'anthropic': 'Anthropic'}.get(provider, provider)} model call failed: {check['error']}"
    return msg
