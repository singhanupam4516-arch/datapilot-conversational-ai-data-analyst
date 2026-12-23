"""The server creates its own Atlas Vector Search index when it is missing."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

from app.config import get_settings
from app.services import vector_store


class FakeCursor:
    def __init__(self, items):
        self.items = items

    async def __aiter__(self):
        for item in self.items:
            yield item


def fake_db(existing_indexes):
    db = MagicMock()
    db.list_collection_names = AsyncMock(return_value=[])
    db.create_collection = AsyncMock()
    db.command = AsyncMock()
    db.__getitem__.return_value.aggregate.return_value = FakeCursor(existing_indexes)
    return db


def test_creates_a_missing_index():
    db = fake_db([])
    asyncio.run(vector_store.ensure_vector_index(db))
    index = db.command.await_args.args[0]["indexes"][0]
    assert index["name"] == get_settings().vector_index_name
    assert index["definition"]["fields"][0]["numDimensions"] == 384


def test_keeps_an_existing_index():
    db = fake_db([{"name": get_settings().vector_index_name, "status": "READY"}])
    asyncio.run(vector_store.ensure_vector_index(db))
    db.command.assert_not_awaited()


def test_failure_does_not_stop_the_server():
    db = fake_db([])
    db.command = AsyncMock(side_effect=RuntimeError("no permission"))
    asyncio.run(vector_store.ensure_vector_index(db))
