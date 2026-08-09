"""File-backed prompt loading by pinned version + Langfuse mirroring.

The canonical store is the database (design/03 §3); the in-repo files under
backend/prompts seed it. This store therefore ONLY serves exact pins: a role
plus a version id plus the stored content hash — never 'latest'. Langfuse
mirroring is reporting, never authority.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from procuregraph.infrastructure.llm.errors import PromptHashMismatchError, UnknownRoleError
from procuregraph.infrastructure.llm.structured import PromptSelection


def content_hash(content: str) -> str:
    """sha256 hex digest — the same convention scripts/generate_prompt.py pins."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PromptPin:
    """An exact prompt version pin: role, version id, and expected hash."""

    role: str
    version_id: str
    content_hash: str


@dataclass(frozen=True)
class LoadedPrompt:
    """A hash-verified prompt ready for execution and mirroring."""

    role: str
    version_id: str
    content: str
    content_hash: str

    def selection(self) -> PromptSelection:
        return PromptSelection(name=self.role, version=self.version_id, content=self.content)


class LangfuseMirror(Protocol):
    """Port: mirrors a loaded prompt version into the metrics UI."""

    def mirror(self, prompt: LoadedPrompt) -> None:
        """Best-effort registration of the version; never authoritative."""
        ...


class NullLangfuseMirror:
    """Default mirror: does nothing (Langfuse is optional reporting)."""

    def mirror(self, prompt: LoadedPrompt) -> None:
        """Deliberately ignore the prompt."""


class _PromptCreator(Protocol):
    def create_prompt(self, *, name: str, prompt: str, labels: list[str]) -> object: ...


class LangfuseSdkMirror:
    """Thin real mirror over an injected Langfuse-like client."""

    def __init__(self, client: _PromptCreator) -> None:
        self._client = client

    def mirror(self, prompt: LoadedPrompt) -> None:
        """Register the version under its role name; version id becomes a label."""
        self._client.create_prompt(
            name=prompt.role,
            prompt=prompt.content,
            labels=[prompt.version_id],
        )


def default_langfuse_client() -> _PromptCreator:  # pragma: no cover - real SDK constructor
    # Imports and constructs the real Langfuse SDK client; exercised only in
    # credentialed environments, never in unit tests (design/05 §4 tier 1).
    from langfuse import Langfuse  # noqa: PLC0415 — optional dep, imported only when configured

    return cast("_PromptCreator", Langfuse())


def langfuse_mirror_from_env(
    env: Mapping[str, str],
    client_factory: Callable[[], _PromptCreator] = default_langfuse_client,
) -> LangfuseMirror:
    """Real mirror only when Langfuse credentials are configured; else a no-op."""
    if env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY"):
        return LangfuseSdkMirror(client_factory())
    return NullLangfuseMirror()


class FilePromptStore:
    """Loads role prompt files from a prompts directory, verifying pinned hashes."""

    def __init__(self, root: Path, mirror: LangfuseMirror | None = None) -> None:
        self._root = root
        self._mirror = mirror if mirror is not None else NullLangfuseMirror()

    def load(self, pin: PromptPin) -> LoadedPrompt:
        """Read roles/{role}.md, verify the pin's hash, and mirror the version."""
        path = self._root / "roles" / f"{pin.role}.md"
        if not path.is_file():
            raise UnknownRoleError(f"no prompt file for role {pin.role!r} at {path}")
        content = path.read_text(encoding="utf-8")
        digest = content_hash(content)
        if digest != pin.content_hash:
            raise PromptHashMismatchError(
                f"role {pin.role!r} version {pin.version_id!r}: file hash {digest} "
                f"does not match pinned hash {pin.content_hash}"
            )
        loaded = LoadedPrompt(
            role=pin.role,
            version_id=pin.version_id,
            content=content,
            content_hash=digest,
        )
        self._mirror.mirror(loaded)
        return loaded


class PinnedPromptResolver:
    """PromptResolver over a fixed set of pins (loaded once, hash-verified)."""

    def __init__(self, store: FilePromptStore, pins: tuple[PromptPin, ...]) -> None:
        self._selections = {pin.role: store.load(pin).selection() for pin in pins}

    def resolve(self, role: str) -> PromptSelection:
        selection = self._selections.get(role)
        if selection is None:
            raise UnknownRoleError(f"no pinned prompt for role {role!r}")
        return selection
