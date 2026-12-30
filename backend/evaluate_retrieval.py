"""
检索评估脚本
用于测试固定问题的检索效果，建立基线。
"""

import asyncio
import json
import sys
from pathlib import Path
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.document import Document
from app.services.retrieval import RetrievalService
from app.services.embedding import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.providers.qdrant_vector_store import QdrantVectorStore
from app.providers.siliconflow_embedding import SiliconFlowEmbeddingProvider

# 每条用例记录期望文档，评估时可以判断是否命中，而不只是打印检索结果。
TEST_CASES = [
    {
        "question": "在联合类型与交叉类型中，哪种更适合定义多模态AI输出？",
        "expected_document": "一、TypeScript与类型系统（20题）.pdf",
    },
    {
        "question": "如何用 TypeScript 的泛型与条件类型实现灵活的类型推导？",
        "expected_document": "一、TypeScript与类型系统（20题）.pdf",
    },
    {
        "question": "前端状态管理有哪些常见方案？",
        "expected_document": "三、前端状态管理与数据流（21题）.pdf",
    },
    {
        "question": "如何优化前端渲染性能？",
        "expected_document": "四、性能优化与渲染（20题）.pdf",
    },
    {
        "question": "在万条级别的AI对话历史中，如何实现毫秒级搜索与过滤？",
        "expected_document": "四、性能优化与渲染（20题）.pdf",
    },
    {
        "question": "TypeScript 中如何用类型守卫处理动态变化的 AI 接口返回字段？",
        "expected_document": "一、TypeScript与类型系统（20题）.pdf",
    },
    {
        "question": "如何用模板字面量类型约束 AI 返回的日期和 ID 格式？",
        "expected_document": "一、TypeScript与类型系统（20题）.pdf",
    },
    {
        "question": "请设计一个定位虚拟化渲染方案，用于超长AI生成内容的平滑滚动与快速定位",
        "expected_document": "四、性能优化与渲染（20题）.pdf",
    },
    {
        "question": "知识库问答场景下，如何设计前端的引用展示？",
        "expected_document": "ai-app-dev-interview-guide.md",
    },
    {
        "question": "多模态 AI 输出为什么不适合用交叉类型定义？",
        "expected_document": "一、TypeScript与类型系统（20题）.pdf",
    },
    {
        "question": "什么是 RAG？解决什么问题？",
        # 这份项目笔记目前没有评估题。补上后，Hit@5 才能检查它会不会被检索到。
        "expected_document": "AI应用开发面试题.md",
    },
    {
        "question": "请设计一个支持断线重连和消息去重的 SSE 客户端，并处理 AI 长文本生成中的网络抖动问题",
        # 流式 PDF 目前没有评估题。文件名要和知识库中的名称完全一致。
        "expected_document": "二、流式处理与实时通信（25题）.pdf",
    },
    {
        "question": "如何设计一个AI前端项目的标准化目录结构？",
        # 工程化 PDF 目前没有评估题。文件名在 ）和 .pdf 之间有一个空格。
        "expected_document": "七、AI工程化与前端工具链（18题） .pdf",
    },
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


def hit_at_k(results: list, expected_document: str) -> bool:
    """前 K 条里只要出现期望文档名，就算命中。K 由调用方传入的结果条数决定。"""
    expected = expected_document.strip()
    if not expected:
        return False
    return any((chunk.document_name or "").strip() == expected for chunk in results)


PLACEHOLDER_DOCUMENT = "请改成知识库里的真实文件名"


def find_missing_expected_documents(
    expected_names: list[str],
    existing_names: list[str],
) -> list[str]:
    """找出评估集里有、但当前知识库没有的期望文档名。"""
    existing = {name.strip() for name in existing_names}
    missing: list[str] = []
    for name in expected_names:
        cleaned = name.strip()
        # 占位名也算缺失，避免把“还没填文件名”统计成检索未命中
        if not cleaned or cleaned == PLACEHOLDER_DOCUMENT or cleaned not in existing:
            if cleaned not in missing:
                missing.append(cleaned or name)
    return missing


def compare_case_hits(
    previous_cases: list[dict],
    current_cases: list[dict],
) -> list[str]:
    """找出命中结果和基线不一致的题目。"""
    previous_hits = {
        case["question"]: case["hit"]
        for case in previous_cases
    }
    changed: list[str] = []
    for case in current_cases:
        question = case["question"]
        if question not in previous_hits:
            changed.append(question)
            continue
        if previous_hits[question] != case["hit"]:
            changed.append(question)
    return changed


def load_document_names(db, knowledge_base_id: int) -> list[str]:
    """读取指定知识库里的文档名，供评估前核对标签。"""
    rows = db.execute(
        select(Document.name).where(Document.knowledge_base_id == knowledge_base_id)
    ).scalars().all()
    return list(rows)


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
    hits = 0
    case_results = []

    try:
        existing_names = load_document_names(db, knowledge_base_id)
        missing_names = find_missing_expected_documents(
            [case["expected_document"] for case in TEST_CASES],
            existing_names,
        )
        if missing_names:
            print("评估集里的期望文档不在当前知识库中，先不要计算 Hit@5：")
            for name in missing_names:
                print(f"- {name}")
            raise SystemExit(1)

        for i, case in enumerate(TEST_CASES, 1):
            question = case["question"]
            expected_document = case["expected_document"]
            print(f"\n{'='*60}")
            print(f"问题 {i}: {question}")
            print(f"期望文档: {expected_document}")
            print(f"{'='*60}")

            results = await retrieval_service.search(
                db=db,
                query=question,
                limit=5,
                knowledge_base_id=knowledge_base_id,
            )

            # 空结果按未命中计；即使后面还要打印片段，命中也要先记下来。
            if hit_at_k(results, expected_document):
                hits += 1
                print("Hit@5: 命中")
            else:
                print("Hit@5: 未命中")

            case_results.append(
                {
                    "question": question,
                    "expected_document": expected_document,
                    "hit": hit_at_k(results, expected_document),
                }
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

        total = len(TEST_CASES)
        rate = hits / total if total else 0
        print(f"\nHit@5 总结: {hits}/{total} = {rate:.0%}")

        baseline_path = Path(__file__).resolve().parent / "evaluation_baseline.json"
        current_result = {
            "knowledge_base_id": knowledge_base_id,
            "k": 5,
            "hits": hits,
            "total": total,
            "hit_rate": rate,
            "cases": case_results,
        }

        # 已有基线时只比较，不覆盖。基线要留着给以后改检索时对照。
        if baseline_path.exists():
            previous = json.loads(baseline_path.read_text(encoding="utf-8"))
            changed_questions = compare_case_hits(previous.get("cases", []), case_results)
            print(
                f"相对基线: {previous.get('hits')}/{previous.get('total')} -> {hits}/{total}"
            )
            if changed_questions:
                print("命中结果发生变化的题目：")
                for question in changed_questions:
                    print(f"- {question}")
            else:
                print("各题命中结果与基线一致")
        else:
            baseline_path.write_text(
                json.dumps(current_result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"基线已写入: {baseline_path}")

    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(evaluate(parse_knowledge_base_id(sys.argv)))
