"""
检索评估脚本
用于测试固定问题的检索效果，建立基线。
"""

import asyncio
from app.core.database import SessionLocal
from app.services.retrieval import RetrievalService
from app.services.embedding import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.providers.qdrant_vector_store import QdrantVectorStore
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider

# 测试问题
TEST_QUESTIONS = [
    "在联合类型与交叉类型中，哪种更适合定义多模态AI输出？",
    "如何用 TypeScript 的泛型与条件类型实现灵活的类型推导？",
    "前端状态管理有哪些常见方案？",
    "如何优化前端渲染性能？",
    "流式处理与实时通信有哪些实现方式？",
]


async def evaluate():
    # 组装服务（和 ChatService 里一样）
    embedding_provider = SiliconFlowEmbeddingProvider()
    embedding_service = EmbeddingService(embedding_provider)

    vector_store = QdrantVectorStore(host="localhost", port=6333)
    vector_store_service = VectorStoreService(vector_store)

    retrieval_service = RetrievalService(
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    db = SessionLocal()

    try:
        for i, question in enumerate(TEST_QUESTIONS, 1):
            print(f"\n{'='*60}")
            print(f"问题 {i}: {question}")
            print(f"{'='*60}")

            results = await retrieval_service.search(
                db=db,
                query=question,
                limit=5,
                knowledge_base_id=14,  # 你测试用的知识库
            )

            if not results:
                print("未检索到结果")
                continue

            for rank, chunk in enumerate(results, 1):
                print(f"\n【Top {rank}】score={chunk.score:.4f}")
                print(f"文档: {chunk.document_name}")
                print(f"知识库: {chunk.knowledge_base_name} (ID: {chunk.knowledge_base_id})")
                print(f"片段序号: {chunk.chunk_index}")
                print(f"内容预览: {chunk.content[:100].replace(chr(10), ' ')}...")

    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(evaluate())