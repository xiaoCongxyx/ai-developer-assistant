from sqlalchemy.orm import Session

from app.schemas.retrieval import RetrievedChunk
from app.services.document_chunk import (
    get_document_chunks_by_ids,
)

from app.services.embedding import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.core.config import settings

import math

# 过量召回倍数：先取 limit * 3 条候选，
# 给按文档去重留出余量，避免单份文档占满候选后结果不足。
CANDIDATE_MULTIPLIER = 3


class RetrievalService:
    """
    知识检索服务。
    知识检索服务 —— 向量检索 + 关系库补全 + 保序返回 + 脏数据兜底
    流程：问题→转向量→Qdrant查相似→拿ID查原文→按相似度重排→返回结构化结果

    Query
      ↓
    Embedding
      ↓
    Vector Search
      ↓
    Top-K Chunks
    """

    def __init__(
        self, 
        embedding_service: EmbeddingService, 
        vector_store_service: VectorStoreService
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service

    async def search(
        self, db: Session, 
        query: str, 
        # None：用 Settings 的 Top-K；避免默认参数在定义时绑死数字
        limit: int | None = None, 
        knowledge_base_id: int | None = None, 
        score_threshold: float | None = None
    ) -> list[RetrievedChunk]:
        """
        检索相关文档片段
        
        参数：
            db: 数据库会话
            query: 用户问题文本
            limit: 返回最相关数量
        返回：
            按相似度降序排列的结构化文档片段
        """

        # 用户问题不能为空
        query = query.strip()

        if not query:
            return []

        # limit 控制最多召回多少个 Chunk；未传则读配置
        # score_threshold 为 None 时，向量库不做绝对分数过滤，
        # 只使用后面的相对阈值。需要绝对阈值的调用方再显式传入。
        if limit is None:
            limit = settings.RETRIEVAL_TOP_K
        if limit <= 0:
            raise ValueError("limit 必须大于 0")

        if (
            score_threshold is not None
            and not math.isfinite(score_threshold)
        ):
            raise ValueError("score_threshold 必须是有限数值")

        # 1. Query 也必须经过 Embedding
        embeddings = await self.embedding_service.embed_texts([query])

        if not embeddings:
            return []

        query_vector = embeddings[0]

        # 2. 向量搜索 Qdrant Vector Search
        # limit 是最终返回条数；先过量取候选，去重过滤后再截回
        candidate_limit = limit * CANDIDATE_MULTIPLIER
        vector_results = await self.vector_store_service.search(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            query_vector=query_vector,
            limit=candidate_limit,
            knowledge_base_id=knowledge_base_id,
            score_threshold=score_threshold
        )

        if not vector_results:
            return []

        # 3. 获取 Qdrant 返回的 Chunk ID
        chunk_ids = [
            result["id"]
            for result in vector_results
        ]

        # 4. 批量查询 SQLite
        chunks = get_document_chunks_by_ids(db, chunk_ids)

        # 5. 建立 ID → Chunk 映射
        #
        # 为什么？
        # SQL IN 查询不保证返回顺序与 chunk_ids 一致。
        chunks_map = {
          chunk.id: chunk
          for chunk in chunks
        }

        # 6. 按 Qdrant 相似度排序结果重新组装
        retrieved_chunks = []

        for result in vector_results:
            chunk_id = result["id"]
            chunk = chunks_map.get(chunk_id)

            # Qdrant 中可能存在旧 Point，
            # 但 SQLite 中对应 Chunk 已不存在。
            if chunk is None:
                continue

            retrieved_chunks.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    document_id=chunk.document_id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    score=result["score"],
                    document_name=chunk.document.name if chunk.document else None,
                    knowledge_base_id=chunk.document.knowledge_base_id if chunk.document else None,
                    knowledge_base_name=chunk.document.knowledge_base.name if chunk.document and chunk.document.knowledge_base else None,
                )
            )
        
        # =========================
        # 文档级去重：同一文档最多保留最高分的 N 个 Chunk（N 来自配置）
        # 目的：减少冗余内容，提升检索结果多样性
        # =========================
        from collections import defaultdict

        # 按文档 ID 分组
        doc_groups = defaultdict(list)
        for chunk in retrieved_chunks:
            doc_groups[chunk.document_id].append(chunk)
        
        # 按文档 ID 分组后，按分数降序，取前 N 个（N 来自配置）
        deduped_chunks = []
        per_doc = settings.RETRIEVAL_MAX_CHUNKS_PER_DOCUMENT
        for doc_id, chunks in doc_groups.items():
            top_chunks = sorted(chunks, key=lambda x: x.score, reverse=True)[:per_doc]
            deduped_chunks.extend(top_chunks)

        # 最终再按分数整体排序
        deduped_chunks.sort(key=lambda x: x.score, reverse=True)

        # =========================
        # 相对阈值过滤：只保留 >= 最高分 * ratio 的结果（ratio 来自配置）
        # =========================
        if deduped_chunks:
            max_score = deduped_chunks[0].score
            retrieve_threshold = max_score * settings.RETRIEVAL_RELATIVE_SCORE_RATIO

            # 过滤掉分数小于相对阈值的 Chunk
            filtered_chunks = [
                chunk
                for chunk in deduped_chunks
                if chunk.score >= retrieve_threshold
            ]
        else:
            filtered_chunks = []

        # 内容去重：同一份正文只保留分数最高的一份
        # filtered_chunks 已按分数降序，按顺序遍历时第一次出现的就是最高分
        unique_chunks = []
        seen_contents = set()
        for chunk in filtered_chunks:
            # 用完整正文判断，避免前缀相同、结论不同的片段被误删
            content_key = chunk.content.strip()
            if content_key in seen_contents:
                continue
            seen_contents.add(content_key)
            unique_chunks.append(chunk)

        # 去重后再截回 limit，空出的名额由后面的候选补上
        return unique_chunks[:limit]
