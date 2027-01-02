"""向量检索基础设施故障必须上抛，不能伪装成零命中。"""

import unittest
from unittest.mock import AsyncMock, MagicMock

from app.services.vector_store import VectorStoreService


class TestVectorStoreSearchErrors(unittest.IsolatedAsyncioTestCase):
    async def test_search_failure_raises_runtime_error(self):
        store = MagicMock()
        store.search = AsyncMock(side_effect=RuntimeError("qdrant down"))
        service = VectorStoreService(store)

        with self.assertRaises(RuntimeError) as ctx:
            await service.search(
                collection_name="document_chunks",
                query_vector=[0.1, 0.2],
                limit=5,
            )

        self.assertIn("向量检索失败", str(ctx.exception))
        store.search.assert_awaited_once()

    async def test_empty_query_vector_returns_empty(self):
        store = MagicMock()
        store.search = AsyncMock()
        service = VectorStoreService(store)

        result = await service.search(
            collection_name="document_chunks",
            query_vector=[],
            limit=5,
        )

        self.assertEqual(result, [])
        store.search.assert_not_called()
