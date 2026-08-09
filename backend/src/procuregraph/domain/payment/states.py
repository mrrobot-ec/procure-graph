"""ProposalState vocabulary: canonical lowercase strings mirroring the DB CHECK."""

from __future__ import annotations

from enum import StrEnum


class ProposalState(StrEnum):
    PROPOSED = "proposed"
    POLICY_ALLOWED = "policy_allowed"
    POLICY_BLOCKED = "policy_blocked"
    POLICY_ESCALATED = "policy_escalated"
    RESERVED = "reserved"
    EXECUTING = "executing"
    SETTLED = "settled"
    FAILED = "failed"
    COMPENSATED = "compensated"
