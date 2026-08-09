"""LLM adapter assembly."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from langfuse.openai import AsyncOpenAI  # type: ignore[attr-defined]  # incomplete SDK stubs

from procuregraph.composition.settings import Settings
from procuregraph.infrastructure.llm.client import OpenAiChatClient
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.prompt_store import (
    FilePromptStore,
    PinnedPromptResolver,
    PromptPin,
)
from procuregraph.infrastructure.llm.structured import LlmConfig, StructuredLLM
from procuregraph.infrastructure.seeds.fixture_llm import FixtureChatClient


def build_llm(settings: Settings, metrics: PromptMetrics | None) -> StructuredLLM:
    store = FilePromptStore(settings.prompt_root)
    resolver = PinnedPromptResolver(store, _prompt_pins(settings.schema_root))
    client = (
        OpenAiChatClient(AsyncOpenAI(api_key=settings.openai_api_key))
        if settings.llm_is_live
        else FixtureChatClient(settings.environ)
    )
    return StructuredLLM(
        client=cast("OpenAiChatClient", client),
        prompts=resolver,
        metrics=metrics if metrics is not None else PromptMetrics(),
        config=LlmConfig(model=settings.openai_model),
    )


def _prompt_pins(schema_root: Path) -> tuple[PromptPin, ...]:
    raw: object = json.loads((schema_root / "prompt_pins.json").read_text("utf-8"))
    pins = cast("Mapping[str, Mapping[str, str]]", raw)
    return tuple(
        PromptPin(role=role, version_id=entry["version_id"], content_hash=entry["content_hash"])
        for role, entry in sorted(pins.items())
    )
