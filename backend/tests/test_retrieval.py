
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import math

from app.core.config import settings
from app.services.retrieval import RetrievalService


class TestRetrievalService(unittest.IsolatedAsyncioTestCase):
    """
    RetrievalService 单元测试。

    测试重点：
    1. Score Threshold 是否正确向下传递
    2. 非法参数是否被拦截
    3. 空检索结果是否正常处理
    4. Chunk 是否按照 Qdrant 返回顺序组装
    """

    def setUp(self):
        # Mock EmbeddingService，不调用真实 Embedding API
        self.embedding_service = SimpleNamespace(
            embed_texts=AsyncMock(
                return_value=[[0.1, 0.2, 0.3]]
            )
        )

        # Mock VectorStoreService，不连接真实 Qdrant
        self.vector_store_service = SimpleNamespace(
            search=AsyncMock()
        )

        self.service = RetrievalService(
            embedding_service=self.embedding_service,
            vector_store_service=self.vector_store_service
        )

    async def test_score_threshold_none(self):
        """None 表示不启用分数阈值"""

        self.vector_store_service.search.return_value = []

        result = await self.service.search(
            db=None,
            query="测试问题",
            score_threshold=None
        )

        self.assertEqual(result, [])

        self.vector_store_service.search.assert_awaited_once_with(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            query_vector=[0.1, 0.2, 0.3],
            limit=5,
            knowledge_base_id=None,
            score_threshold=None
        )

    async def test_score_threshold_forwarding(self):
        """验证 0.7 能正确传递到 VectorStoreService"""

        self.vector_store_service.search.return_value = []

        await self.service.search(
            db=None,
            query="测试问题",
            score_threshold=0.7
        )

        kwargs = self.vector_store_service.search.await_args.kwargs

        self.assertEqual(kwargs["score_threshold"], 0.7)

    async def test_high_threshold_empty_result(self):
        """高于实际最高分数时，应能正常处理空结果"""

        self.vector_store_service.search.return_value = []

        result = await self.service.search(
            db=None,
            query="测试问题",
            score_threshold=1.1
        )

        self.assertEqual(result, [])

    async def test_invalid_nan_threshold(self):
        """NaN 必须被拦截"""

        with self.assertRaises(ValueError):
            await self.service.search(
                db=None,
                query="测试问题",
                score_threshold=float("nan")
            )

        self.embedding_service.embed_texts.assert_not_awaited()

    async def test_invalid_infinite_threshold(self):
        """正负无穷必须被拦截"""

        for value in [math.inf, -math.inf]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    await self.service.search(
                        db=None,
                        query="测试问题",
                        score_threshold=value
                    )

        self.embedding_service.embed_texts.assert_not_awaited()

    async def test_invalid_limit(self):
        """limit 必须大于 0"""

        with self.assertRaises(ValueError):
            await self.service.search(
                db=None,
                query="测试问题",
                limit=0
            )

        self.embedding_service.embed_texts.assert_not_awaited()

    async def test_empty_query(self):
        """空问题不应该触发 Embedding 和向量搜索"""

        result = await self.service.search(
            db=None,
            query="   "
        )

        self.assertEqual(result, [])

        self.embedding_service.embed_texts.assert_not_awaited()
        self.vector_store_service.search.assert_not_awaited()

    async def test_chunk_order_preserved(self):
        """SQLite 返回顺序不同，也必须保留 Qdrant 的排序"""

        vector_results = [
            {"id": "chunk-2", "score": 0.9},
            {"id": "chunk-1", "score": 0.8}
        ]

        # 故意让 SQLite 返回顺序与 Qdrant 不一致
        db_chunks = [
            SimpleNamespace(
                id="chunk-1",
                document_id=1,
                chunk_index=0,
                content="第一段"
            ),
            SimpleNamespace(
                id="chunk-2",
                document_id=1,
                chunk_index=1,
                content="第二段"
            )
        ]

        self.vector_store_service.search.return_value = vector_results

        with patch(
            "app.services.retrieval.get_document_chunks_by_ids",
            return_value=db_chunks
        ), patch(
            "app.services.retrieval.RetrievedChunk",
            side_effect=lambda **kwargs: SimpleNamespace(**kwargs)
        ):
            result = await self.service.search(
                db=None,
                query="测试问题"
            )

        self.assertEqual(
            [item.chunk_id for item in result],
            ["chunk-2", "chunk-1"]
        )

        self.assertEqual(
            [item.score for item in result],
            [0.9, 0.8]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
