"""Shared chat-client contract for fixture and SDK-bound transports."""

import json
from dataclasses import dataclass, field
from typing import Any, cast

import pytest

from procuregraph.infrastructure.llm.client import (
    STRUCTURED_SEED,
    ChatClient,
    ChatReply,
    ChatRequest,
    OpenAiChatClient,
)
from procuregraph.infrastructure.seeds.fixture_llm import FixtureChatClient

REQUEST = ChatRequest(
    model="contract-model",
    system_prompt="Compile the mandate.",
    user_content="Classify 1000 tickets under the supplied mandate.",
    schema_name="mandate_compiler_output",
    json_schema={"type": "object"},
    temperature=0.0,
    seed=STRUCTURED_SEED,
    max_tokens=700,
)


@dataclass
class _Message:
    content: str
    refusal: None = None


@dataclass
class _Choice:
    message: _Message


@dataclass
class _Response:
    choices: list[_Choice]
    system_fingerprint: str = "sdk-bound"


class _Completions:
    async def create(self, **_kwargs: object) -> _Response:
        return _Response([_Choice(_Message('{"mandate": {"objective": "contract"}}'))])


@dataclass
class _Chat:
    completions: _Completions = field(default_factory=_Completions)


@dataclass
class _SdkStub:
    chat: _Chat = field(default_factory=_Chat)


@pytest.fixture(params=("fixture", "sdk-bound"))
def chat_client(request: pytest.FixtureRequest) -> ChatClient:
    if request.param == "fixture":
        return FixtureChatClient({})
    return OpenAiChatClient(cast("Any", _SdkStub()))


async def test_chat_clients_return_the_same_boundary_shape(chat_client: ChatClient) -> None:
    reply = await chat_client.complete(REQUEST)

    assert isinstance(reply, ChatReply)
    assert reply.refusal is None
    assert reply.system_fingerprint
    assert isinstance(json.loads(cast(str, reply.content)), dict)
