"""upsert 前应幂等创建 collection，避免空 Qdrant 写入 NOT_FOUND。"""

import unittest
from unittest.mock import AsyncMock, MagicMock


from app.providers.qdrant_vector_store import QdrantVectorStore


class TestQdrantUpsertEnsuresCollection(unittest.IsolatedAsyncioTestCase):
    async def test_upsert_calls_create_collection_with_vector_size(self):
        store = QdrantVectorStore.__new__(QdrantVectorStore)
        store.client = MagicMock()
        store.client.upsert = AsyncMock()
        store.create_collection = AsyncMock()

        points = [
            {
                "id": 1,
                "vector": [0.1, 0.2, 0.3],
                "payload": {"document_id": 9},
            }
        ]

        await store.upsert("document_chunks", points)

        store.create_collection.assert_awaited_once_with(
            collection_name="document_chunks",
            vector_size=3,
        )
        store.client.upsert.assert_awaited_once()

    async def test_delete_skips_when_collection_missing(self):
        store = QdrantVectorStore.__new__(QdrantVectorStore)
        store.client = MagicMock()
        collections = MagicMock()
        collections.collections = []
        store.client.get_collections = AsyncMock(return_value=collections)
        store.client.delete = AsyncMock()

        await store.delete_by_document_id("document_chunks", 1)

        store.client.delete.assert_not_called()
