"""Evidence classes: how a quality number was observed (canonical vocabulary).

Confidence penalty grows in declaration order — what matters is whether we
observed the production service, not whether we paid (product spec §4).
"""

from __future__ import annotations

from enum import StrEnum


class EvidenceClass(StrEnum):
    MEASURED_PRODUCTION = "measured_production"
    MEASURED_TRIAL = "measured_trial"
    PROVIDER_CLAIM = "provider_claim"
