"""Run the identical Rain application-port contract against mock and live adapters."""

from tests.unit.infrastructure.rails.rain.rain_port_contract import RainPortContract


class TestMockAndLiveRainPorts(RainPortContract):
    """The inherited tests are parameterized by the shared ``rain_ports`` fixture."""
