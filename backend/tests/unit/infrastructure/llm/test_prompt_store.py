"""FilePromptStore pins, hash checks, and Langfuse mirroring behavior."""

from pathlib import Path

import pytest

from procuregraph.infrastructure.llm.errors import PromptHashMismatchError, UnknownRoleError
from procuregraph.infrastructure.llm.prompt_store import (
    FilePromptStore,
    LangfuseSdkMirror,
    LoadedPrompt,
    NullLangfuseMirror,
    PinnedPromptResolver,
    PromptPin,
    content_hash,
    langfuse_mirror_from_env,
)

CONTENT = "## ROLE\nYou are the buyer.\n"


@pytest.fixture
def prompts_root(tmp_path: Path) -> Path:
    (tmp_path / "roles").mkdir()
    (tmp_path / "roles" / "buyer.md").write_text(CONTENT, encoding="utf-8")
    return tmp_path


def _pin(role: str = "buyer", digest: str | None = None) -> PromptPin:
    return PromptPin(
        role=role,
        version_id=f"{role}-v7",
        content_hash=digest if digest is not None else content_hash(CONTENT),
    )


class RecordingMirror:
    def __init__(self) -> None:
        self.mirrored: list[LoadedPrompt] = []

    def mirror(self, prompt: LoadedPrompt) -> None:
        self.mirrored.append(prompt)


def test_load_verifies_hash_and_mirrors(prompts_root: Path):
    mirror = RecordingMirror()
    store = FilePromptStore(prompts_root, mirror=mirror)

    loaded = store.load(_pin())

    assert loaded.content == CONTENT
    assert loaded.version_id == "buyer-v7"
    assert loaded.content_hash == content_hash(CONTENT)
    assert mirror.mirrored == [loaded]
    assert loaded.selection().name == "buyer"
    assert loaded.selection().version == "buyer-v7"


def test_load_rejects_unknown_role(prompts_root: Path):
    store = FilePromptStore(prompts_root)

    with pytest.raises(UnknownRoleError, match="narrator"):
        store.load(_pin(role="narrator"))


def test_load_rejects_hash_drift(prompts_root: Path):
    store = FilePromptStore(prompts_root)

    with pytest.raises(PromptHashMismatchError, match="does not match pinned hash"):
        store.load(_pin(digest="0" * 64))


def test_resolver_serves_pins_and_rejects_unpinned_roles(prompts_root: Path):
    resolver = PinnedPromptResolver(FilePromptStore(prompts_root), (_pin(),))

    assert resolver.resolve("buyer").content == CONTENT
    with pytest.raises(UnknownRoleError, match="no pinned prompt"):
        resolver.resolve("narrator")


def test_null_mirror_ignores_prompts():
    prompt = LoadedPrompt(
        role="buyer", version_id="v1", content=CONTENT, content_hash=content_hash(CONTENT)
    )
    assert NullLangfuseMirror().mirror(prompt) is None


def test_sdk_mirror_registers_version_as_label():
    class FakeLangfuse:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def create_prompt(self, *, name: str, prompt: str, labels: list[str]) -> object:
            self.calls.append({"name": name, "prompt": prompt, "labels": labels})
            return object()

    fake = FakeLangfuse()
    prompt = LoadedPrompt(
        role="buyer", version_id="v7", content=CONTENT, content_hash=content_hash(CONTENT)
    )

    LangfuseSdkMirror(fake).mirror(prompt)

    assert fake.calls == [{"name": "buyer", "prompt": CONTENT, "labels": ["v7"]}]


def test_mirror_from_env_is_noop_without_credentials():
    mirror = langfuse_mirror_from_env({}, client_factory=lambda: pytest.fail("not called"))
    assert isinstance(mirror, NullLangfuseMirror)


def test_mirror_from_env_builds_sdk_mirror_with_credentials():
    class FakeClient:
        def create_prompt(self, *, name: str, prompt: str, labels: list[str]) -> object:
            return (name, prompt, labels)

    mirror = langfuse_mirror_from_env(
        {"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk"},
        client_factory=FakeClient,
    )
    assert isinstance(mirror, LangfuseSdkMirror)
