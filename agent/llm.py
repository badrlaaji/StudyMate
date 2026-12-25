"""LLM provider factory and the single structured-call helper."""

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from agent.cache import CACHE_DIR, cache_get, cache_key, cache_put
from agent.tracing import set_attributes, span
from config import ROOT, get_env, load_env
from errors import AppError

# Lowest thinking level, for speed (values listed by langchain-google-genai).
THINKING_LEVEL = "minimal"
# 1 = a single request, no SDK retry: 429 handling is done below.
MAX_RETRIES = 1
TIMEOUT_S = 60.0
# 429 (quota) or 5xx (overloaded) without a suggested delay: wait, then 1 retry.
DEFAULT_WAIT_S = 60.0
RETRYABLE = (ModelRateLimitError, ModelAPIError)
# Also "server errors" for LangChain, but waiting a minute does not bring the network.
UNREACHABLE = (ModelConnectionError, ModelTimeoutError)
KEY_NAMES = {
    "gemini": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY",),
}
KEY_PAGES = {
    "gemini": "aistudio.google.com/apikey",
    "openrouter": "openrouter.ai/settings/keys",
}
# OpenRouter: an open model behind an OpenAI-compatible address.
OPENROUTER_URL = "https://openrouter.ai/api/v1"
OPENROUTER_OPTIONS = {
    # Only hosts that follow the JSON schema, and that neither keep nor reuse the texts.
    "provider": {"require_parameters": True, "data_collection": "deny"},
    "reasoning": {"effort": "low"},  # faster
}
MAX_OUTPUT_TOKENS = 1500
# REST errors say "'retryDelay': '37s'", gRPC ones "retry_delay { seconds: 37".
RETRY_DELAY = re.compile(r"retry_?delay\D{0,20}?(\d+(?:\.\d+)?)", re.IGNORECASE)
QUOTA_MESSAGE = (
    "LLM unavailable (429 quota or 5xx overload). Wait a minute, or until the daily "
    "quota resets, then run again: cached answers are kept."
)
KEY_MESSAGE = (
    "{provider} refused the API key, or there is none: set {name} in .env ({page}), "
    "then restart the API."
)
NETWORK_MESSAGE = "The LLM cannot be reached: check the Internet connection."
OFFLINE_MESSAGE = (
    "LLM_OFFLINE=1 and no recorded answer for this prompt: the prompt changed. "
    "Re-record the answers with: uv run python -m eval.regression record"
)


def llm_provider() -> str:
    """LLM_PROVIDER of .env: "gemini" (full version) or "openrouter" (public API)."""
    provider = get_env("LLM_PROVIDER")
    if provider not in KEY_NAMES:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")
    return provider


def has_llm_key() -> bool:
    """True if the provider's key is set (its validity is only known by calling)."""
    load_env()
    names = KEY_NAMES.get(os.environ.get("LLM_PROVIDER", ""), KEY_NAMES["gemini"])
    return any(os.environ.get(name, "").strip() for name in names)


def key_error() -> AppError:
    """The provider's key is missing or refused: say which one and where to get it."""
    provider = llm_provider()
    name, page = KEY_NAMES[provider][0], KEY_PAGES[provider]
    message = KEY_MESSAGE.format(provider=provider.title(), name=name, page=page)
    return AppError("llm_key", message)


def gemini_llm() -> BaseChatModel:
    """Gemini, for the full version."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=get_env("LLM_MODEL"),
        thinking_level=THINKING_LEVEL,
        max_retries=MAX_RETRIES,
        timeout=TIMEOUT_S,
    )


def openrouter_llm() -> BaseChatModel:
    """An open-weight model served through OpenRouter, for the public API."""
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=get_env("LLM_MODEL"),
        base_url=OPENROUTER_URL,
        api_key=get_env("OPENROUTER_API_KEY"),
        extra_body=OPENROUTER_OPTIONS,
        max_tokens=MAX_OUTPUT_TOKENS,
        max_retries=0,
        timeout=TIMEOUT_S,
    )


def get_llm() -> BaseChatModel:
    """Return the chat model set by LLM_PROVIDER and LLM_MODEL in .env."""
    provider = llm_provider()
    if not has_llm_key():
        raise key_error()
    return openrouter_llm() if provider == "openrouter" else gemini_llm()


def retry_delay(error: Exception) -> float:
    """Return the server's suggested wait from a 429 error, else 60 s."""
    match = RETRY_DELAY.search(str(error))
    return float(match.group(1)) if match else DEFAULT_WAIT_S


def max_wait() -> float:
    """Longest accepted wait before the retry; beyond it, fail at once."""
    return float(get_env("LLM_MAX_WAIT_S", str(DEFAULT_WAIT_S)))


def cache_folder() -> Path:
    """LLM_CACHE_DIR (relative to the project) if set, else .cache/llm."""
    return ROOT / get_env("LLM_CACHE_DIR", str(CACHE_DIR))


def is_offline() -> bool:
    """True when LLM calls are forbidden (CI): only recorded answers are used."""
    return get_env("LLM_OFFLINE", "0") == "1"


def parse_output[T: BaseModel](output) -> tuple[T, dict]:
    """Structured output read with include_raw: the object, and the token counts."""
    if isinstance(output, BaseModel):  # test fakes return the object itself
        return output, {}
    if output.get("parsing_error") is not None or output.get("parsed") is None:
        raise output.get("parsing_error") or ValueError("No structured output.")
    usage = getattr(output.get("raw"), "usage_metadata", None) or {}
    tokens = {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
    return output["parsed"], tokens


def error_kind(error: Exception) -> str:
    """ "429" for the quota, "5xx" for an overloaded server, else "other"."""
    if isinstance(error, ModelRateLimitError):
        return "429"
    return "5xx" if isinstance(error, ModelAPIError) else "other"


def to_app_error(error: ModelError) -> AppError:
    """Give a failed LLM call its code, so the page can say what to do."""
    refused = (ModelAuthenticationError, ModelPermissionDeniedError)
    # Gemini answers 400 (not 401) to a wrong key: only the text tells.
    if isinstance(error, refused) or "api key" in str(error).lower():
        return key_error()
    if isinstance(error, UNREACHABLE):
        return AppError("llm_network", NETWORK_MESSAGE)
    if isinstance(error, RETRYABLE):
        code = "quota" if error_kind(error) == "429" else "overload"
        return AppError(code, QUOTA_MESSAGE)
    return AppError("llm", f"The LLM refused the request: {error}")


def call_llm(
    runnable, prompt: str, errors: list[str], sleep: Callable[[float], None]
) -> dict:
    """Call the LLM; after a 429 or a 5xx, wait and retry once."""
    try:
        return runnable.invoke(prompt)
    except ModelError as error:
        errors.append(error_kind(error))
        if not isinstance(error, RETRYABLE) or isinstance(error, UNREACHABLE):
            raise to_app_error(error) from error
        delay = retry_delay(error)
        if delay > max_wait():
            raise to_app_error(error) from error
        sleep(delay)
    try:
        return runnable.invoke(prompt)
    except ModelError as error:
        errors.append(error_kind(error))
        raise to_app_error(error) from error


def call_attributes(errors: list[str], outcome: str, tokens: dict) -> dict:
    """What a trace keeps about one live LLM call (never the user's identity)."""
    counts = {"errors_429": errors.count("429"), "errors_5xx": errors.count("5xx")}
    return {"cached": False, "outcome": outcome, **counts, **tokens}


def invoke_structured[T: BaseModel](
    schema: type[T],
    prompt: str,
    llm: BaseChatModel | None = None,
    cache_dir: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Ask the LLM for a `schema` object: disk cache, then one retry after 429/5xx.

    Traced when tracing is on: latency (span time), tokens, cache hit, 429/5xx errors.
    """
    cache_dir = cache_dir or cache_folder()
    model = get_env("LLM_MODEL")
    key = cache_key(model, prompt)
    info = {"model": model, "prompt_chars": len(prompt)}
    with span(schema.__name__, "CHAT_MODEL", info) as current:
        cached = cache_get(key, cache_dir)
        if cached is not None:
            set_attributes(current, {"cached": True})
            return schema.model_validate(cached)
        if is_offline():
            raise AppError("offline", OFFLINE_MESSAGE)
        runnable = (llm or get_llm()).with_structured_output(schema, include_raw=True)
        errors: list[str] = []
        try:
            output = call_llm(runnable, prompt, errors, sleep)
        except AppError:
            set_attributes(current, call_attributes(errors, "failed", {}))
            raise
        result, tokens = parse_output(output)
        set_attributes(current, call_attributes(errors, "ok", tokens))
    cache_put(key, result.model_dump(), cache_dir)
    return result
