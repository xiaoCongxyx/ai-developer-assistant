import asyncio
import os
import unittest
from collections import defaultdict

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.services.retrieval import RetrievalService
from app.services.embedding import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.providers.qdrant_vector_store import QdrantVectorStore
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider


def parse_eval_knowledge_base_id(raw: str) -> int | None:
    """空字符串表示没有提供 ID；非法值抛出 ValueError。"""
    value = raw.strip()
    if not value:
        return None

    knowledge_base_id = int(value)
    if knowledge_base_id <= 0:
        raise ValueError("知识库 ID 必须是正整数")
    return knowledge_base_id


class TestRetrievalDedupAnalysis(unittest.IsolatedAsyncioTestCase):
    """
    诊断检索结果中的重复情况（只读分析，不修改数据）
    """

    async def asyncSetUp(self):
        embedding_provider = SiliconFlowEmbeddingProvider()
        embedding_service = EmbeddingService(embedding_provider)

        # 与运行时同一套配置，诊断结果才对应当前环境。
        vector_store = QdrantVectorStore(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
            prefer_grpc=settings.QDRANT_PREFER_GRPC,
        )
        vector_store_service = VectorStoreService(vector_store)

        self.retrieval_service = RetrievalService(
            embedding_service=embedding_service,
            vector_store_service=vector_store_service,
        )

        self.db: Session = SessionLocal()

    async def asyncTearDown(self):
        self.db.close()

    def _knowledge_base_id(self) -> int:
        raw = os.environ.get("EVAL_KNOWLEDGE_BASE_ID", "")
        try:
            knowledge_base_id = parse_eval_knowledge_base_id(raw)
        except ValueError:
            self.skipTest("EVAL_KNOWLEDGE_BASE_ID 必须是正整数")

        if knowledge_base_id is None:
            self.skipTest("请设置环境变量 EVAL_KNOWLEDGE_BASE_ID")
        return knowledge_base_id

    async def test_analyze_duplicate_in_retrieval(self):
        """
        用几个真实问题做检索，观察同一知识库内的重复/高度相似片段
        """
        test_queries = [
            "TypeScript 类型系统",
            "联合类型与交叉类型",
            "流式处理",
        ]

        knowledge_base_id = self._knowledge_base_id()

        print("\n========== 检索结果重复诊断 ==========\n")

        for query in test_queries:
            print(f"【查询】{query}")
            print("-" * 50)

            chunks = await self.retrieval_service.search(
                db=self.db,
                query=query,
                limit=10,
                knowledge_base_id=knowledge_base_id,
            )

            # 按文档分组统计
            by_doc = defaultdict(list)
            for c in chunks:
                by_doc[c.document_id].append(c)

            print(f"返回 {len(chunks)} 条结果，涉及 {len(by_doc)} 个文档\n")

            for doc_id, doc_chunks in by_doc.items():
                if len(doc_chunks) >= 2:
                    print(f"  文档 {doc_id} ({doc_chunks[0].document_name}) 有 {len(doc_chunks)} 条结果：")
                    for c in doc_chunks:
                        preview = c.content[:60].replace("\n", " ") if c.content else ""
                        print(f"    - chunk_index={c.chunk_index}, score={c.score:.4f}, preview={preview}...")
                    print()

            print()