"""Provider seed rows: env resolution and stable ids; SQL runs in integration."""

from procuregraph.infrastructure.seeds.providers import provider_rows


def test_rows_carry_stable_ids_and_mock_defaults() -> None:
    rows = provider_rows({})
    assert [row["id"] for row in rows] == [
        "exactflow",
        "budgetflow",
        "legacybatch",
        "giftcardhub",
    ]
    assert rows[0]["endpoint_url"] == "http://localhost:8001/providers/exactflow"
    assert rows[0]["trial_endpoint_url"] is None
    assert rows[2]["trial_endpoint_url"] == "http://localhost:8001/providers/legacybatch/trial"
    assert rows[3]["endpoint_url"] == "https://giftcardhub.example/checkout"


def test_rows_resolve_endpoints_from_the_environment() -> None:
    rows = provider_rows(
        {
            "EXACTFLOW_ENDPOINT_URL": "http://compose:8001/providers/exactflow",
            "LEGACYBATCH_TRIAL_ENDPOINT_URL": "http://compose:8001/providers/legacybatch/trial",
        }
    )
    assert rows[0]["endpoint_url"] == "http://compose:8001/providers/exactflow"
    assert rows[2]["trial_endpoint_url"] == "http://compose:8001/providers/legacybatch/trial"
    assert rows[1]["endpoint_url"] == "http://localhost:8001/providers/budgetflow"
