"""Database verification behavior."""
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.init import DatabaseInitializer
from app.db.session import Base


@pytest.mark.asyncio
async def test_missing_index_does_not_fail_database_verification(caplog):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(text("DROP INDEX ix_products_barcode"))

        initializer = DatabaseInitializer(engine, "sqlite+aiosqlite:///:memory:")
        await initializer._verify_database_objects()

        assert "missing non-critical indexes" in caplog.text
        assert "op.create_index('ix_products_barcode'" in caplog.text
    finally:
        await engine.dispose()


def test_postgres_index_definition_match_ignores_generated_name():
    expected = DatabaseInitializer._index_spec(
        "products",
        next(
            index
            for index in Base.metadata.tables["products"].indexes
            if index.name == "ix_products_barcode"
        ),
    )
    existing = DatabaseInitializer._pg_index_spec(
        "products_barcode_idx",
        'CREATE INDEX products_barcode_idx ON public.products USING btree (barcode)',
    )

    assert existing == expected
