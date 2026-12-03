import unittest

from app.core.config import settings
from app.core.database import SessionLocal
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider
from app.providers.qdrant_vector_store import QdrantVectorStore
from app.services.embedding import EmbeddingService
from app.services.retrieval import RetrievalService
from app.services.vector_store import VectorStoreService

import app.models


class TestQdrantScoreThreshold(unittest.IsolatedAsyncioTestCase):
    """RAG 真实检索 + Score Threshold 集成测试"""

    async def asyncSetUp(self):
        # 1. Embedding 服务
        embedding_provider = SiliconFlowEmbeddingProvider()
        self.embedding_service = EmbeddingService(embedding_provider)

        # 2. Qdrant Provider
        self.qdrant = QdrantVectorStore(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
        )

        # 3. VectorStore Service
        self.vector_store_service = VectorStoreService(self.qdrant)

        # 4. Retrieval Service
        self.retrieval_service = RetrievalService(
            embedding_service=self.embedding_service,
            vector_store_service=self.vector_store_service,
        )

        # 5. SQLite Session
        self.db = SessionLocal()

    async def asyncTearDown(self):
        self.db.close()
        await self.qdrant.close()

    async def test_real_rag_retrieval(self):
        query = "4. 如何实现模型调用的请求合并"

        # ============================================================
        # 1. 不设置阈值：获取原始 Top-K
        # ============================================================

        baseline = await self.retrieval_service.search(
            db=self.db,
            query=query,
            limit=10,
            score_threshold=None,
        )

        print("\n")
        print("=" * 70)
        print("========== 原始 RAG 检索结果 ==========")
        print("=" * 70)

        self.assertTrue(
            baseline,
            "没有检索到任何结果，请检查 Qdrant 和 SQLite 数据。",
        )

        for index, item in enumerate(baseline, start=1):
            print(f"\n【Top {index}】")
            print(f"Chunk ID     : {item.chunk_id}")
            print(f"Document ID  : {item.document_id}")
            print(f"Chunk Index  : {item.chunk_index}")
            print(f"Score        : {item.score:.6f}")
            print("Content:")
            print("-" * 70)
            print(item.content)
            print("-" * 70)

        # ============================================================
        # 2. score_threshold = 0.60
        # ============================================================

        filtered = await self.retrieval_service.search(
            db=self.db,
            query=query,
            limit=10,
            score_threshold=0.60,
        )

        print("\n")
        print("=" * 70)
        print("========== threshold = 0.60 ==========")
        print("=" * 70)

        for index, item in enumerate(filtered, start=1):
            print(f"\n【Top {index}】")
            print(f"Chunk ID     : {item.chunk_id}")
            print(f"Document ID  : {item.document_id}")
            print(f"Chunk Index  : {item.chunk_index}")
            print(f"Score        : {item.score:.6f}")
            print("Content:")
            print("-" * 70)
            print(item.content)
            print("-" * 70)

        # 所有结果都必须满足阈值
        self.assertTrue(
            all(item.score >= 0.60 for item in filtered),
            "存在 Score < 0.60 的结果",
        )

        # ============================================================
        # 3. 验证过滤结果是 baseline 的子集
        # ============================================================

        baseline_ids = {item.chunk_id for item in baseline}
        filtered_ids = {item.chunk_id for item in filtered}

        self.assertTrue(
            filtered_ids.issubset(baseline_ids),
            "threshold 过滤后的结果不属于原始 Top-K",
        )

        # ============================================================
        # 4. threshold = 1.1
        # ============================================================

        filtered_high = await self.retrieval_service.search(
            db=self.db,
            query=query,
            limit=10,
            score_threshold=1.1,
        )

        print("\n")
        print("=" * 70)
        print("========== threshold = 1.1 ==========")
        print("=" * 70)
        print(f"结果数量: {len(filtered_high)}")

        self.assertEqual(
            len(filtered_high),
            0,
            "threshold = 1.1 时预期没有结果",
        )

        # ============================================================
        # 5. 输出最终统计
        # ============================================================

        print("\n")
        print("=" * 70)
        print("========== 检索统计 ==========")
        print("=" * 70)

        print(f"原始结果数量      : {len(baseline)}")
        print(f"threshold=0.60    : {len(filtered)}")
        print(f"被过滤数量        : {len(baseline) - len(filtered)}")
        print(f"threshold=1.1     : {len(filtered_high)}")

        if baseline:
            scores = [item.score for item in baseline]

            print(f"最高 Score        : {max(scores):.6f}")
            print(f"最低 Score        : {min(scores):.6f}")