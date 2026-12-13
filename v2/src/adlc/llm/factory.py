"""The model for each stage, from adlc.yaml. `mock` stages get none: the caller passes scripts."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from adlc.core.config import AdlcConfig, ModelConfig
from adlc.core.settings import Settings
from adlc.llm import anthropic, openai
from adlc.llm.base import LLM

# provider -> (the .env name, make_client, the adapter)


@dataclass(frozen=True)
class Provider:
    env_name: str
    make_client: Callable[..., httpx.AsyncClient]
    adapter: Callable[[httpx.AsyncClient, str, str | None], LLM]


PROVIDERS = {
    "anthropic": Provider("ANTHROPIC_API_KEY", anthropic.make_client, anthropic.AnthropicLLM),
    "openai": Provider("OPENAI_API_KEY", openai.make_client, openai.OpenAILLM),
}


class ModelSetupError(RuntimeError):
    pass


def api_key(settings: Settings, provider: str) -> str:
    if provider not in PROVIDERS:
        raise ModelSetupError(f"no adapter yet for the provider {provider!r}")
    name = PROVIDERS[provider].env_name
    key = getattr(settings, name.lower())
    if key is None:
        raise ModelSetupError(f"{name} is not set in .env")
    return str(key.get_secret_value())


def build_llms(
    config: AdlcConfig,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, LLM]:
    """One adapter per stage that is not `mock`, sharing one HTTP client per provider."""
    llms: dict[str, LLM] = {}
    clients: dict[str, httpx.AsyncClient] = {}
    for stage, model in config.models.items():
        if model.provider == "mock":
            continue
        key = api_key(settings, model.provider)  # a clear error before anything is built
        provider = PROVIDERS[model.provider]
        if model.provider not in clients:
            clients[model.provider] = provider.make_client(key, transport=transport)
        llms[stage] = provider.adapter(clients[model.provider], model.model, model.effort)
    return llms


@asynccontextmanager
async def llm_session(model: ModelConfig, key: str) -> AsyncIterator[LLM]:
    """A model with its own HTTP client, closed afterwards. For code on its own event loop."""
    provider = PROVIDERS[model.provider]
    async with provider.make_client(key) as client:
        yield provider.adapter(client, model.model, model.effort)
