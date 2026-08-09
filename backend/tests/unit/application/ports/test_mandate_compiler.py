"""MandateCompilerPort: transcription only — validation happens in the domain."""

from procuregraph.application.ports.mandate_compiler import MandateCompilerPort
from tests.unit.application.conftest import demo_envelope
from tests.unit.application.fakes import FakeMandateCompiler


async def test_the_fake_satisfies_the_protocol() -> None:
    compiler: MandateCompilerPort = FakeMandateCompiler(demo_envelope())
    envelope = await compiler.compile("Process 1,000 tickets ...")
    mandate = envelope["mandate"]
    assert isinstance(mandate, dict)
    assert mandate["total_budget_minor"] == 2000
