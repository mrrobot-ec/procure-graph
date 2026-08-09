"""InMemoryReplayStore passes the shared ReplayStore contract."""

from providers_mock.dedup.memory import InMemoryReplayStore

from .replay_store_contract import ReplayStoreContract


class TestInMemoryReplayStore(ReplayStoreContract):
    def make_store(self) -> InMemoryReplayStore:
        return InMemoryReplayStore()
