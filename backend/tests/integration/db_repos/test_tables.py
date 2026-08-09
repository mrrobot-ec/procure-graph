from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from procuregraph.infrastructure.db.tables import metadata


def reflected_columns(connection: Connection) -> dict[str, set[str]]:
    inspector = inspect(connection)
    return {
        table_name: {str(column["name"]) for column in inspector.get_columns(table_name)}
        for table_name in metadata.tables
    }


async def test_core_tables_have_exact_migration_column_inventory(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        actual = await connection.run_sync(reflected_columns)
    expected = {
        name: {column.name for column in table.columns} for name, table in metadata.tables.items()
    }
    assert actual == expected
