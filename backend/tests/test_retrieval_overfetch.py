import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.config import settings
from app.services.retrieval import RetrievalService


class TestRetrievalOverfetch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # 固定过滤参数，避免本机 .env 影响测试结果
        for name, value in (
            ("RETRIEVAL_MAX_CHUNKS_PER_DOCUMENT", 2),
            ("RETRIEVAL_RELATIVE_SCORE_RATIO", 0.85),
        ):
            patcher = patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def _search(self, document_ids: list[int], limit: int):
        # 按传入顺序生成排名，越靠前分数越高
        chunks = [
            SimpleNamespace(
                id=i + 1,
                document_id=doc_id,
                chunk_index=i,
                content=f"片段{i + 1}",
                document=None,
            )
            for i, doc_id in enumerate(document_ids)
        ]
        hits = [{"id": c.id, "score": 0.9 - i * 0.001} for i, c in enumerate(chunks)]

        embedding = MagicMock()
        embedding.embed_texts = AsyncMock(return_value=[[0.1, 0.2]])

        # 像真实向量库一样，只返回请求的条数
        async def fake_search(**kwargs):
            return hits[: kwargs["limit"]]

        store = MagicMock()
        store.search = AsyncMock(side_effect=fake_search)
        service = RetrievalService(embedding, store)

        with patch(
            "app.services.retrieval.get_document_chunks_by_ids",
            side_effect=lambda db, ids: [c for c in chunks if c.id in ids],
        ):
            return await service.search(db=MagicMock(), query="问题", limit=limit)

    async def test_backfills_from_other_documents(self):
        # 前 5 条同属文档 1：去重后应由后面的文档补足
        result = await self._search([1, 1, 1, 1, 1, 2, 3, 4], limit=5)
        self.assertEqual([c.document_id for c in result], [1, 1, 2, 3, 4])

    async def test_result_never_exceeds_limit(self):
        result = await self._search([1, 2, 3, 4, 5, 6, 7, 8], limit=5)
        self.assertEqual(len(result), 5)
