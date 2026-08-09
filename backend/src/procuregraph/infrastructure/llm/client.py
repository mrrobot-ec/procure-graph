"""Chat transport: the narrow client contract and the AsyncOpenAI adapter.

The protocol carries exactly what StructuredLLM consumes; OpenAI SDK types
stay inside OpenAiChatClient (anti-corruption per design/07 §3).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, cast

from langfuse.openai import AsyncOpenAI  # type: ignore[attr-defined]  # incomplete SDK stubs
from openai.types.chat import ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat

from procuregraph.application.ports.errors import LlmTransportError

STRUCTURED_SEED = 20_260_804


@dataclass(frozen=True)
class ChatRequest:
    """One structured chat completion request (design/05 §1 usage contract)."""

    model: str
    system_prompt: str
    user_content: str
    schema_name: str
    json_schema: Mapping[str, object]
    temperature: float
    seed: int
    max_tokens: int
    trusted_content: str | None = None
    tools: tuple[Mapping[str, object], ...] = ()
    parallel_tool_calls: bool = False

    def __post_init__(self) -> None:
        if self.temperature != 0.0:
            raise ValueError("structured LLM temperature must be 0")
        if isinstance(self.seed, bool) or self.seed != STRUCTURED_SEED:
            raise ValueError(f"structured LLM seed must be pinned to {STRUCTURED_SEED}")
        if isinstance(self.max_tokens, bool) or self.max_tokens <= 0:
            raise ValueError("structured LLM max_tokens must be a positive integer")
        if self.parallel_tool_calls:
            raise ValueError("structured LLM calls must disable parallel tool calls")


@dataclass(frozen=True)
class ChatReply:
    """The consumed slice of a chat completion response."""

    content: str | None
    refusal: str | None
    system_fingerprint: str | None


class ChatClient(Protocol):
    """Port: sends one structured chat request and returns the reply slice."""

    async def complete(self, request: ChatRequest) -> ChatReply:
        """Execute the request; transport failures raise, refusals return."""
        ...


class OpenAiChatClient:
    """ChatClient over an injected AsyncOpenAI instance."""

    def __init__(self, client: AsyncOpenAI) -> None:
        self._client = client

    async def complete(self, request: ChatRequest) -> ChatReply:
        """Execute via chat.completions with a strict json_schema response format."""
        raw_messages: list[dict[str, str]] = [{"role": "system", "content": request.system_prompt}]
        if request.trusted_content is not None:
            raw_messages.append({"role": "developer", "content": request.trusted_content})
        if request.user_content:
            raw_messages.append({"role": "user", "content": request.user_content})
        messages = cast(
            "list[ChatCompletionMessageParam]",
            raw_messages,  # vendor boundary: SDK role unions do not narrow from a built list
        )
        response_format = cast(
            "ResponseFormat",
            {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "strict": True,
                    "schema": dict(request.json_schema),
                },
            },  # vendor boundary: same SDK-union narrowing limitation
        )
        options: dict[str, object] = {
            "model": request.model,
            "messages": messages,
            "response_format": response_format,
            "temperature": request.temperature,
            "seed": request.seed,
            "max_tokens": request.max_tokens,
        }
        if request.tools:
            options["tools"] = [dict(tool) for tool in request.tools]
            options["parallel_tool_calls"] = request.parallel_tool_calls
        vendor_options = cast("Any", options)  # SDK kwargs are an untyped overload boundary
        try:
            response = await self._client.chat.completions.create(**vendor_options)
        except Exception as error:
            raise LlmTransportError("model transport failed") from error
        message = response.choices[0].message
        return ChatReply(
            content=message.content,
            refusal=message.refusal,
            system_fingerprint=response.system_fingerprint,
        )
