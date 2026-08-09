# Vendored Langfuse Compose

`docker-compose.yml` was fetched from the official `langfuse/langfuse` repository at
tag `v3.225.0`. ProcureGraph pins the two Langfuse images to `3.225.0`, renames the
included PostgreSQL service to `langfuse-postgres` to avoid colliding with the app
database, and supplies local-only bootstrap credentials for a zero-setup demo.

The remaining services and settings track the upstream file. Replace every development
secret before exposing this stack outside a local machine.
