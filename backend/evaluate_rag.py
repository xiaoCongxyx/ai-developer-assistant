import asyncio
from app.core.database import SessionLocal
from app.core.config import settings
from app.services.retrieval import RetrievalService
from app.services.embedding import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider
from app.providers.qdrant_vector_store import QdrantVectorStore

# 评估问题列表
QUESTIONS = [
    "在大型AI应用中，如何用Zustand或Redux Toolkit管理多轮对话、生成任务、用户配置等复杂状态？",
    "如何用XState或状态图建模AI Agent的完整工作流（包括工具调用、条件分支、错误处理）？",
    "在微前端架构下，多个AI功能模块需要共享当前模型版本状态，如何设计跨应用状态同步方案？",
    "如何用immer或immutable.js优化AI对话列表的不可变更新，避免深拷贝导致的性能问题？",
    "如何用Recoil或Jotai的原子机制实现AI生成参数的细粒度响应式更新？",
]


async def main():
    db = SessionLocal()
    try:
        embedding_provider = SiliconFlowEmbeddingProvider()
        embedding_service = EmbeddingService(embedding_provider)

        vector_store = QdrantVectorStore(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
        )
        vector_store_service = VectorStoreService(vector_store)

        retrieval_service = RetrievalService(
            embedding_service=embedding_service,
            vector_store_service=vector_store_service,
        )

        print("=" * 60)
        print("RAG 检索评估报告")
        print("=" * 60)

        for idx, question in enumerate(QUESTIONS, 1):
            print(f"\n【问题 {idx}】")
            print(question)
            print("-" * 40)

            results = await retrieval_service.search(
                db=db,
                query=question,
                limit=5,
                knowledge_base_id=14,  # 使用当前存在的知识库
            )

            if not results:
                print("未检索到结果")
                continue

            for i, chunk in enumerate(results, 1):
                print(f"  Top {i} | score={chunk.score:.4f} | {chunk.document_name} | 片段{chunk.chunk_index}")

        print("\n" + "=" * 60)
        print("评估完成")

    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())