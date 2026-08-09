"""Schema-wide constants mirrored from design/02 (roles, immutability, channels).

These are the few schema facts application code and tests need by name; the
schema itself lives in alembic/versions (design/02 §3 is the authority).
"""

from typing import Final

APP_RW_ROLE: Final = "app_rw"
MIGRATOR_ROLE: Final = "migrator"

# Financial history tables: append-only triggers + REVOKE UPDATE/DELETE/TRUNCATE
# from app_rw (design/02 §0). prompt_versions additionally allows NULL->value
# updates of gated_at/eval_report, enforced by its own trigger.
APPEND_ONLY_TABLES: Final = (
    "journals",
    "journal_lines",
    "events",
    "policy_evaluations",
    "approval_decisions",
    "prompt_versions",
)

LEDGER_NOTIFY_CHANNEL: Final = "events"
LEDGER_HASH_BYTES: Final = 32
