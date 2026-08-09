"""The full cold-stack sequence, executed against real containers.

This is the smoke report (`docs/review/stack-smoke.md`) turned into a test: a
clean `down -v`, a build, health, role bootstrap, `alembic upgrade head` AS THE
MIGRATOR ROLE (never a superuser workaround), an idempotent seed, and the HTTP
surface. Everything here shells out to the real `docker compose` — there are no
fakes, because the failures this catches (a role that cannot log in, a mock
service that is secretly `python -m http.server`, a host port collision, or a
web/API trust-boundary regression) only exist outside Python.

Marked `stack` and excluded from default runs:

    uv run pytest tests/integration/stack -m stack
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.stack

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
RAIN_STUB = Path(__file__).with_name("mock_rain_stub.py")
CORE_SERVICES = ("postgres", "providers-mock", "api", "web")
WEB_PORT = os.environ.get("WEB_PORT", "4173")
PROVIDERS_MOCK_PORT = os.environ.get("PROVIDERS_MOCK_PORT", "8001")
PG_PORT = os.environ.get("PG_PORT", "15432")
MIGRATOR_URL = f"postgresql+psycopg://migrator:migrator@localhost:{PG_PORT}/procuregraph"
APP_URL = f"postgresql+psycopg://app_rw:app_rw@localhost:{PG_PORT}/procuregraph"
WEB_API_URL = f"http://localhost:{WEB_PORT}/api"
HEALTH_TIMEOUT_SECONDS = 180
CHECKOUT_PROJECT = "procuregraphcheckout"
CHECKOUT_STUB = "procuregraph-checkout-rain-stub"
CHECKOUT_PROVIDER_PORT = "18001"
CHECKOUT_PG_PORT = "25432"


def compose(*args: str, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 — fixed argv, no shell, repo-local compose file
        ["docker", "compose", *args],  # noqa: S607 — docker resolved from PATH by design
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def checkout_compose(*args: str, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "PG_PORT": CHECKOUT_PG_PORT,
        "PROVIDERS_MOCK_PORT": CHECKOUT_PROVIDER_PORT,
        "MOCK_RAIN_URL": f"http://{CHECKOUT_STUB}:8080/mock-rain/authorize",
    }
    return subprocess.run(  # noqa: S603 - fixed argv, isolated Compose project
        ["docker", "compose", "-p", CHECKOUT_PROJECT, *args],  # noqa: S607 - executable and argv are fixed by the stack test
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=environment,
    )


def http_status(url: str, timeout: float = 5.0) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 — localhost http
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


def http_body(url: str, timeout: float = 5.0) -> str:
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 — localhost http
        return response.read().decode("utf-8")


def wait_for_healthy(deadline_seconds: int = HEALTH_TIMEOUT_SECONDS) -> dict[str, str]:
    """Poll compose until every core service reports healthy, or give up loudly."""
    deadline = time.monotonic() + deadline_seconds
    states: dict[str, str] = {}
    while time.monotonic() < deadline:
        result = compose("ps", "--format", "json", timeout=60)
        states = {}
        for line in result.stdout.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            states[str(row["Service"])] = str(row.get("Health") or row.get("State"))
        if all(states.get(service) == "healthy" for service in CORE_SERVICES):
            return states
        time.sleep(3)
    return states


@pytest.fixture(scope="module")
def cold_stack() -> dict[str, str]:
    """Destroy everything, then boot in the ONE order a deployment can use.

    The API reads `ledger_heads` the moment its broadcaster starts, so it cannot
    come up before migrations. Bootstrap (the postgres init scripts) -> migrate
    as `migrator` -> seed -> API. Booting the API first is not a slower variant
    of this sequence; it is a crash.
    """
    down = compose("down", "-v", "--remove-orphans")
    assert down.returncode == 0, down.stderr
    data = compose("up", "-d", "--build", "postgres", "providers-mock")
    assert data.returncode == 0, data.stderr
    assert wait_for_healthy_services(("postgres", "providers-mock"))
    upgrade = alembic(MIGRATOR_URL, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    assert seed_demo().returncode == 0
    up = compose("up", "-d", "--build", "api", "web")
    assert up.returncode == 0, up.stderr
    states = wait_for_healthy()
    assert all(states.get(service) == "healthy" for service in CORE_SERVICES), (
        f"core services not healthy: {states}; logs:\n{compose('logs', '--tail', '40').stdout}"
    )
    return states


def wait_for_healthy_services(services: tuple[str, ...], deadline_seconds: int = 120) -> bool:
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        result = compose("ps", "--format", "json", timeout=60)
        states = {}
        for line in result.stdout.splitlines():
            if line.strip():
                row = json.loads(line)
                states[str(row["Service"])] = str(row.get("Health") or row.get("State"))
        if all(states.get(service) == "healthy" for service in services):
            return True
        time.sleep(3)
    return False


def wait_for_checkout_provider(deadline_seconds: int = 180) -> bool:
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        result = checkout_compose("ps", "--format", "json", timeout=60)
        for line in result.stdout.splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("Service") == "providers-mock" and row.get("Health") == "healthy":
                    return True
        time.sleep(3)
    return False


@pytest.fixture(scope="module")
def checkout_stack() -> str:
    """Boot provider + Postgres with a route-strict Rain stub on their real network."""
    checkout_compose("down", "-v", "--remove-orphans")
    remove_stub = subprocess.run(  # noqa: S603 - exact disposable test container
        ["docker", "rm", "-f", CHECKOUT_STUB],  # noqa: S607 - executable and argv are fixed by the stack test
        capture_output=True,
        text=True,
        check=False,
    )
    assert remove_stub.returncode in {0, 1}, remove_stub.stderr
    postgres = checkout_compose("up", "-d", "postgres")
    assert postgres.returncode == 0, postgres.stderr
    stub = subprocess.run(  # noqa: S603 - exact stdlib stub in isolated Compose network
        [  # noqa: S607 - docker is the fixed repository container runtime
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            CHECKOUT_STUB,
            "--network",
            f"{CHECKOUT_PROJECT}_default",
            "--mount",
            f"type=bind,src={RAIN_STUB},dst=/mock_rain_stub.py,readonly",
            "python:3.12-alpine",
            "python",
            "/mock_rain_stub.py",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert stub.returncode == 0, stub.stderr
    providers = checkout_compose("up", "-d", "--build", "providers-mock")
    assert providers.returncode == 0, providers.stderr
    assert wait_for_checkout_provider(), checkout_compose("logs", "providers-mock").stdout
    try:
        yield f"http://localhost:{CHECKOUT_PROVIDER_PORT}/providers/legacybatch/checkout"
    finally:
        checkout_compose("down", "-v", "--remove-orphans")
        subprocess.run(  # noqa: S603 - exact disposable test container cleanup
            ["docker", "rm", "-f", CHECKOUT_STUB],  # noqa: S607 - executable and argv are fixed by the stack test
            capture_output=True,
            text=True,
            check=False,
        )


def checkout(url: str, card_id: str) -> tuple[int, dict[str, object]]:
    request = urllib.request.Request(  # noqa: S310 - fixture supplies localhost HTTP only
        url,
        data=json.dumps({"card_id": card_id}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - URL is a fixed localhost stack endpoint
            return int(response.status), json.loads(response.read())
    except urllib.error.HTTPError as error:
        return int(error.code), json.loads(error.read())


def seed_demo() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "python", "../scripts/seed_demo.py"],  # noqa: S607 - uv from PATH
        cwd=REPOSITORY_ROOT / "backend",
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "DATABASE_URL": APP_URL},
        check=False,
    )


def alembic(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "MIGRATOR_DATABASE_URL": url}
    return subprocess.run(  # noqa: S603 — fixed argv, no shell
        ["uv", "run", "alembic", *args],  # noqa: S607 — uv resolved from PATH by design
        cwd=REPOSITORY_ROOT / "backend",
        capture_output=True,
        text=True,
        timeout=300,
        env=environment,
        check=False,
    )


def test_the_core_services_come_up_healthy_from_a_destroyed_volume(
    cold_stack: dict[str, str],
) -> None:
    assert [cold_stack[service] for service in CORE_SERVICES] == ["healthy"] * 4


def test_composed_legacy_checkout_reaches_full_rain_route_for_approve_and_decline(
    checkout_stack: str,
) -> None:
    approved_status, approved = checkout(checkout_stack, "card-approved")
    declined_status, declined = checkout(checkout_stack, "card-declined")

    assert (approved_status, approved["status"], approved["transaction_id"]) == (
        200,
        "completed",
        "tx-approved",
    )
    assert (declined_status, declined["status"], declined["declined_reason"]) == (
        402,
        "declined",
        "card_inactive",
    )


def test_host_ports_are_env_overridable_with_non_colliding_defaults() -> None:
    """A hard-coded 5432/5433 is what made the smoke unrunnable on a real laptop."""
    rendered = compose("config", timeout=120)
    assert rendered.returncode == 0, rendered.stderr
    published = {
        line.split(":", 1)[1].strip().strip('"')
        for line in rendered.stdout.splitlines()
        if line.strip().startswith("published:")
    }
    # 5432 and 5433 are the two ports the smoke report found already taken on a
    # developer machine; neither may be a default of ours.
    assert "5432" not in published
    assert "5433" not in published
    assert {"15432", "15433"} <= published


def test_the_api_is_compose_private_and_only_web_publishes_the_app_surface() -> None:
    rendered = compose("config", "--format", "json", timeout=120)
    assert rendered.returncode == 0, rendered.stderr
    services = json.loads(rendered.stdout)["services"]

    assert "ports" not in services["api"]
    assert services["api"]["expose"] == ["8000"]
    assert services["web"]["ports"][0]["published"] == WEB_PORT


@pytest.mark.usefixtures("cold_stack")
def test_the_migrator_role_reaches_head_without_a_superuser_workaround() -> None:
    """Bootstrap owns roles, migrations own grants: `migrator` must suffice alone."""
    upgrade = alembic(MIGRATOR_URL, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    current = alembic(MIGRATOR_URL, "current")
    assert current.returncode == 0, current.stderr
    assert "0006" in current.stdout


@pytest.mark.usefixtures("cold_stack")
def test_migrating_again_is_a_no_op() -> None:
    assert alembic(MIGRATOR_URL, "upgrade", "head").returncode == 0
    assert alembic(MIGRATOR_URL, "upgrade", "head").returncode == 0


@pytest.mark.usefixtures("cold_stack")
def test_the_demo_seed_is_idempotent() -> None:
    assert alembic(MIGRATOR_URL, "upgrade", "head").returncode == 0
    environment = {**os.environ, "DATABASE_URL": APP_URL}
    for _ in range(2):
        seeded = subprocess.run(
            ["uv", "run", "python", "../scripts/seed_demo.py"],  # noqa: S607 — uv from PATH
            cwd=REPOSITORY_ROOT / "backend",
            capture_output=True,
            text=True,
            timeout=300,
            env=environment,
            check=False,
        )
        assert seeded.returncode == 0, seeded.stderr
        assert "seed_demo complete" in seeded.stdout


@pytest.mark.usefixtures("cold_stack")
def test_the_api_answers_health() -> None:
    assert json.loads(http_body(f"{WEB_API_URL}/healthz")) == {"status": "ok"}


@pytest.mark.usefixtures("cold_stack")
def test_providers_mock_is_the_real_application_not_a_directory_listing() -> None:
    """The smoke found `python -m http.server` behind this service name."""
    assert http_status(f"http://localhost:{PROVIDERS_MOCK_PORT}/healthz") == 200
    schema = json.loads(http_body(f"http://localhost:{PROVIDERS_MOCK_PORT}/openapi.json"))
    assert schema["info"]["title"] == "ProcureGraph mock providers"
    paths = set(schema["paths"])
    assert "/providers/exactflow/audition" in paths
    assert "/providers/budgetflow/audition" in paths
    assert "/providers/legacybatch/checkout" in paths
    assert "/providers/legacybatch/trial" in paths


@pytest.mark.usefixtures("cold_stack")
def test_a_paid_audition_endpoint_demands_payment_before_work() -> None:
    """x402 gating is the product's premise; an unpaid call must never do work."""
    request = urllib.request.Request(
        f"http://localhost:{PROVIDERS_MOCK_PORT}/providers/exactflow/audition",
        data=json.dumps(
            {"items": [{"id": "stack-x402-1", "text": "Unable to reset password"}]}
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - URL is a fixed localhost stack endpoint
            status = int(response.status)
            headers = response.headers
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        status = int(error.code)
        headers = error.headers
        payload = json.loads(error.read())
    assert status == 402
    assert headers.get("PAYMENT-REQUIRED") is not None
    assert payload["x402Version"] == 2
    assert payload["accepts"][0]["network"] == "eip155:10143"


@pytest.mark.usefixtures("cold_stack")
@pytest.mark.parametrize("path", ["/providers", "/agents"])
def test_the_composed_api_answers_every_route_family(path: str) -> None:
    """Wave-3 finding 5 was a 503 on every route; composition now binds them all."""
    assert http_status(f"{WEB_API_URL}{path}") == 200


@pytest.mark.usefixtures("cold_stack")
def test_mission_creation_reaches_the_domain_instead_of_a_wiring_error() -> None:
    """503 = nothing wired. Anything else means the request reached real code."""
    request = urllib.request.Request(  # noqa: S310 - URL is the fixed nginx localhost surface
        f"{WEB_API_URL}/missions",
        data=json.dumps({"nl_request": "Process 1,000 support tickets."}).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": "stack-cold-1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - URL is a fixed localhost stack endpoint
            status = int(response.status)
    except urllib.error.HTTPError as error:
        status = int(error.code)
    assert status != 503
