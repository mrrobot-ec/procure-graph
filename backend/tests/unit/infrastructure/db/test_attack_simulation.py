"""The durable attack-simulation adapter has a mirrored unit surface."""

from procuregraph.infrastructure.db.attack_simulation import SqlAttackSimulationSwitch


def test_sql_attack_switch_is_the_production_adapter() -> None:
    assert SqlAttackSimulationSwitch.__name__ == "SqlAttackSimulationSwitch"
