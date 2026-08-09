"""IdGenerator protocol is satisfied by any object exposing new_id()."""

from uuid import UUID

from procuregraph.domain.shared.id_generator import IdGenerator


class SequentialIds:
    def __init__(self) -> None:
        self._next = 0

    def new_id(self) -> UUID:
        self._next += 1
        return UUID(int=self._next)


def test_a_sequential_generator_satisfies_the_protocol() -> None:
    ids: IdGenerator = SequentialIds()
    assert ids.new_id() == UUID(int=1)
    assert ids.new_id() == UUID(int=2)
