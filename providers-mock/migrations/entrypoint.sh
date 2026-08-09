#!/bin/sh
set -eu

: "${MIGRATOR_DATABASE_URL:?MIGRATOR_DATABASE_URL is required for provider migrations}"
python -c 'import asyncio, os; from providers_mock.migrations import migrate; asyncio.run(migrate(os.environ["MIGRATOR_DATABASE_URL"]))'
exec "$@"
