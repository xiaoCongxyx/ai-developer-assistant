"""
检索评估脚本
用于测试固定问题的检索效果，建立基线。
"""

import asyncio
import sys
from app.core.config import settings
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
    "TypeScript 中如何用类型守卫处理动态变化的 AI 接口返回字段？",
    "如何用模板字面量类型约束 AI 返回的日期和 ID 格式？",
    "前端在处理 AI 流式输出时，如何避免频繁重渲染？",
    "知识库问答场景下，如何设计前端的引用展示？",
    "多模态 AI 输出为什么不适合用交叉类型定义？",
]


def parse_knowledge_base_id(argv: list[str]) -> int:
    """
    从命令行读取知识库 ID。
    argv 就是 sys.argv：第 0 项是脚本名，第 1 项是知识库 ID。
    """
    if len(argv) != 2:
        raise SystemExit("用法: python evaluate_retrieval.py <知识库ID>")

    try:
        knowledge_base_id = int(argv[1])
    except ValueError:
        raise SystemExit("知识库 ID 必须是整数")

    if knowledge_base_id <= 0:
        raise SystemExit("知识库 ID 必须是正整数")

    return knowledge_base_id


async def evaluate(knowledge_base_id: int):
    # 组装服务（和 ChatService 里一样）
    embedding_provider = SiliconFlowEmbeddingProvider()
    embedding_service = EmbeddingService(embedding_provider)

    # 与运行时同一套配置，避免评估连错环境。
    vector_store = QdrantVectorStore(
        host=settings.QDRANT_HOST,
        port=settings.QDRANT_PORT,
        prefer_grpc=settings.QDRANT_PREFER_GRPC,
    )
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
                knowledge_base_id=knowledge_base_id,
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
    asyncio.run(evaluate(parse_knowledge_base_id(sys.argv)))