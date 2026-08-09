"""seed_providers against real PostgreSQL: run twice → identical state."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from procuregraph.infrastructure.seeds.providers import seed_providers

ENV = {
    "EXACTFLOW_ENDPOINT_URL": "http://providers-mock:8001/providers/exactflow/audition",
    "BUDGETFLOW_ENDPOINT_URL": "http://providers-mock:8001/providers/budgetflow/audition",
    "LEGACYBATCH_ENDPOINT_URL": "http://providers-mock:8001/providers/legacybatch/checkout",
    "LEGACYBATCH_TRIAL_ENDPOINT_URL": "http://providers-mock:8001/providers/legacybatch/trial",
}


async def provider_state(engine: AsyncEngine) -> list[tuple[str, str, str, str | None]]:
    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT id, rail, endpoint_url, trial_endpoint_url"
                    " FROM providers"
                    " WHERE id IN ('exactflow','budgetflow','legacybatch','giftcardhub')"
                    " ORDER BY id"
                )
            )
        ).all()
    return [tuple(row) for row in rows]


async def test_seeding_twice_produces_identical_provider_rows(engine: AsyncEngine) -> None:
    first = await seed_providers(engine, ENV)
    assert sorted(first.inserted) == ["budgetflow", "exactflow", "giftcardhub", "legacybatch"]
    assert first.existing == ()
    state_after_first = await provider_state(engine)

    second = await seed_providers(engine, ENV)
    assert second.inserted == ()
    assert sorted(second.existing) == [
        "budgetflow",
        "exactflow",
        "giftcardhub",
        "legacybatch",
    ]
    assert await provider_state(engine) == state_after_first

    assert state_after_first[1] == (
        "exactflow",
        "x402",
        "http://providers-mock:8001/providers/exactflow/audition",
        None,
    )
    assert state_after_first[3] == (
        "legacybatch",
        "rain_card",
        "http://providers-mock:8001/providers/legacybatch/checkout",
        "http://providers-mock:8001/providers/legacybatch/trial",
    )
