import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.retrieval import RetrievalService


class TestRetrievalContentDedup(unittest.IsolatedAsyncioTestCase):
    async def _search(self, contents: list[str], document_ids: list[int], limit: int):
        chunks = [
            SimpleNamespace(
                id=i + 1,
                document_id=document_ids[i],
                chunk_index=i,
                content=content,
                document=None,
            )
            for i, content in enumerate(contents)
        ]
        hits = [{"id": c.id, "score": 0.9 - i * 0.001} for i, c in enumerate(chunks)]

        embedding = MagicMock()
        embedding.embed_texts = AsyncMock(return_value=[[0.1, 0.2]])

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

    async def test_identical_content_is_returned_once(self):
        duplicated = "部署步骤。" * 40
        result = await self._search(
            [duplicated, duplicated, duplicated + "补充", "其它内容" * 20],
            [1, 1, 2, 3],
            limit=5,
        )

        # 重复的那份被去掉，空位由后面的候选补上
        self.assertEqual([c.document_id for c in result], [1, 2, 3])

    async def test_same_prefix_with_different_ending_is_kept(self):
        prefix = "共同开头。" * 40
        result = await self._search(
            [prefix + "结论甲", prefix + "结论乙"],
            [1, 1],
            limit=5,
        )

        # 前 200 字相同但结论不同，两条都要保留
        self.assertEqual(len(result), 2)
