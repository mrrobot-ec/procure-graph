"""Shared claim/finalize contract suite for every replay-store implementation."""

from collections.abc import AsyncIterator

import pytest

from providers_mock.dedup.port import CachedReply, ClaimStatus, ReplayStore

REPLY = CachedReply(body={"k": "v"}, payment_response_header="hdr-1", status_code=402)


class ReplayStoreContract:
    """Subclasses supply a store; every behavior test remains identical."""

    def make_store(self) -> ReplayStore:
        raise NotImplementedError

    async def close_store(self, store: ReplayStore) -> None:
        """Release implementation-specific resources after one contract test."""

    @pytest.fixture
    async def replay_store(self) -> AsyncIterator[ReplayStore]:
        store = self.make_store()
        yield store
        await self.close_store(store)

    async def test_first_claim_wins_and_followers_observe_the_winner(
        self, replay_store: ReplayStore, request: pytest.FixtureRequest
    ) -> None:
        scope = request.node.nodeid
        first = await replay_store.claim(scope, "pay_a", "hash-1")
        in_progress = await replay_store.claim(scope, "pay_a", "hash-1")
        conflict = await replay_store.claim(scope, "pay_a", "hash-2")

        assert first.status is ClaimStatus.CLAIMED
        assert first.reply is None
        assert in_progress.status is ClaimStatus.IN_PROGRESS
        assert in_progress.reply is None
        assert conflict.status is ClaimStatus.CONFLICT
        assert conflict.reply is None

    async def test_finalize_is_compare_and_swap_then_replays(
        self, replay_store: ReplayStore, request: pytest.FixtureRequest
    ) -> None:
        scope = request.node.nodeid
        await replay_store.claim(scope, "pay_a", "hash-1")

        assert not await replay_store.finalize(scope, "pay_a", "wrong-hash", REPLY)
        assert (await replay_store.claim(scope, "pay_a", "hash-1")).status is (
            ClaimStatus.IN_PROGRESS
        )
        assert await replay_store.finalize(scope, "pay_a", "hash-1", REPLY)
        assert not await replay_store.finalize(scope, "pay_a", "hash-1", REPLY)

        replay = await replay_store.claim(scope, "pay_a", "hash-1")
        conflict = await replay_store.claim(scope, "pay_a", "hash-2")
        assert replay.status is ClaimStatus.COMPLETED
        assert replay.reply == REPLY
        assert conflict.status is ClaimStatus.CONFLICT

    async def test_release_only_removes_the_matching_in_progress_claim(
        self, replay_store: ReplayStore, request: pytest.FixtureRequest
    ) -> None:
        scope = request.node.nodeid
        await replay_store.claim(scope, "pay_a", "hash-1")

        assert not await replay_store.release(scope, "pay_a", "wrong-hash")
        assert (await replay_store.claim(scope, "pay_a", "hash-1")).status is (
            ClaimStatus.IN_PROGRESS
        )
        assert await replay_store.release(scope, "pay_a", "hash-1")
        assert not await replay_store.release(scope, "pay_a", "hash-1")
        assert (await replay_store.claim(scope, "pay_a", "hash-1")).status is (ClaimStatus.CLAIMED)

    async def test_scope_and_payment_id_form_the_identity(
        self, replay_store: ReplayStore, request: pytest.FixtureRequest
    ) -> None:
        scope = request.node.nodeid
        other_scope = f"{scope}:other"

        assert (await replay_store.claim(scope, "pay_a", "hash-1")).status is (ClaimStatus.CLAIMED)
        assert (await replay_store.claim(scope, "pay_b", "hash-1")).status is (ClaimStatus.CLAIMED)
        assert (await replay_store.claim(other_scope, "pay_a", "hash-1")).status is (
            ClaimStatus.CLAIMED
        )
