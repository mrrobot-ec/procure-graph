"""Strongly-typed identifier NewTypes shared across the domain."""

from __future__ import annotations

from typing import NewType
from uuid import UUID

MissionId = NewType("MissionId", UUID)
TaskId = NewType("TaskId", UUID)
PaymentId = NewType("PaymentId", UUID)
AgentId = NewType("AgentId", UUID)
PoolId = NewType("PoolId", UUID)
AccountId = NewType("AccountId", UUID)
OfferId = NewType("OfferId", UUID)
AttemptId = NewType("AttemptId", UUID)
CredentialId = NewType("CredentialId", UUID)
GrantId = NewType("GrantId", UUID)
PromptVersionId = NewType("PromptVersionId", UUID)

ProviderId = NewType("ProviderId", str)
