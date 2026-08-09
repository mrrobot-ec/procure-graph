"""SpendGrant: one-shot revocation and mission-over-org effective precedence."""

import pytest

from procuregraph.domain.agents.errors import AlreadyRevokedError, InvalidGrantError
from procuregraph.domain.agents.grant import effective_grant
from tests.unit.domain.agents.conftest import GATE_INSTANT, make_grant


class TestGrant:
    def test_a_new_grant_is_active(self) -> None:
        grant = make_grant()
        assert grant.is_active
        assert grant.is_mission_scoped

    def test_an_org_grant_has_no_mission(self) -> None:
        assert not make_grant(mission_id=None).is_mission_scoped

    def test_a_per_task_only_grant_has_no_total_cap(self) -> None:
        assert make_grant(max_total_minor=None).max_total is None

    def test_revocation_is_one_shot(self) -> None:
        grant = make_grant()
        grant.revoke(GATE_INSTANT)
        assert not grant.is_active
        assert grant.revoked_at == GATE_INSTANT
        with pytest.raises(AlreadyRevokedError):
            grant.revoke(GATE_INSTANT)

    def test_negative_caps_are_rejected(self) -> None:
        with pytest.raises(InvalidGrantError):
            make_grant(max_per_task_minor=-1)
        with pytest.raises(InvalidGrantError):
            make_grant(max_total_minor=-1)

    def test_an_anonymous_grant_is_rejected(self) -> None:
        grant = make_grant()
        with pytest.raises(InvalidGrantError):
            type(grant)(
                id=grant.id,
                agent_id=grant.agent_id,
                mission_id=grant.mission_id,
                max_per_task=grant.max_per_task,
                granted_by="",
            )

    def test_grants_compare_by_id(self) -> None:
        assert make_grant() == make_grant()
        assert make_grant(uid=1) != make_grant(uid=2)
        assert make_grant() != "not-a-grant"
        assert hash(make_grant()) == hash(make_grant())


class TestEffectivePrecedence:
    def test_an_active_mission_grant_wins_over_the_org_grant(self) -> None:
        mission = make_grant(uid=1)
        org = make_grant(uid=2, mission_id=None)
        assert effective_grant(mission, org) is mission

    def test_a_revoked_mission_grant_falls_back_to_the_org_grant(self) -> None:
        mission = make_grant(uid=1)
        mission.revoke(GATE_INSTANT)
        org = make_grant(uid=2, mission_id=None)
        assert effective_grant(mission, org) is org

    def test_no_mission_grant_means_the_org_grant_applies(self) -> None:
        org = make_grant(uid=2, mission_id=None)
        assert effective_grant(None, org) is org

    def test_everything_revoked_means_no_authority(self) -> None:
        mission = make_grant(uid=1)
        mission.revoke(GATE_INSTANT)
        org = make_grant(uid=2, mission_id=None)
        org.revoke(GATE_INSTANT)
        assert effective_grant(mission, org) is None

    def test_no_grants_at_all_means_no_authority(self) -> None:
        assert effective_grant(None, None) is None

    def test_a_mission_argument_that_is_org_scoped_is_rejected(self) -> None:
        with pytest.raises(InvalidGrantError):
            effective_grant(make_grant(mission_id=None), None)

    def test_an_org_argument_that_is_mission_scoped_is_rejected(self) -> None:
        with pytest.raises(InvalidGrantError):
            effective_grant(None, make_grant())
