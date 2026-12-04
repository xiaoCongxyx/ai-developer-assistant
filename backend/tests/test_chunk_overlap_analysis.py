import unittest
from collections import defaultdict

from sqlalchemy import select

import app.models
from app.core.database import SessionLocal
from app.models.document_chunk import DocumentChunk


class TestChunkOverlapAnalysis(unittest.TestCase):

    def setUp(self):
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_analyze_chunk_overlap(self):
        """
        分析同一文档相邻 Chunk 的实际字符重叠。
        """

        chunks = self.db.execute(
            select(DocumentChunk).order_by(
                DocumentChunk.document_id,
                DocumentChunk.chunk_index
            )
        ).scalars().all()

        documents = defaultdict(list)

        for chunk in chunks:
            documents[chunk.document_id].append(chunk)

        print("\n========== Chunk 重叠分析 ==========")

        total_pairs = 0
        overlap_pairs = 0

        for document_id, document_chunks in documents.items():

            for previous, current in zip(
                document_chunks,
                document_chunks[1:]
            ):
                if current.chunk_index != previous.chunk_index + 1:
                    continue

                total_pairs += 1

                max_overlap = min(
                    len(previous.content),
                    len(current.content)
                )

                overlap = 0

                for size in range(max_overlap, 0, -1):
                    if previous.content[-size:] == current.content[:size]:
                        overlap = size
                        break

                if overlap > 0:
                    overlap_pairs += 1

                print(
                    f"Document={document_id}, "
                    f"Chunk={previous.chunk_index}->{current.chunk_index}, "
                    f"Overlap={overlap}"
                )

        print("\n========== 重叠统计 ==========")
        print(f"相邻 Chunk 数量: {total_pairs}")
        print(f"存在字符重叠的数量: {overlap_pairs}")

        if total_pairs:
            print(
                f"重叠比例: {overlap_pairs / total_pairs:.2%}"
            )

    def test_find_exact_duplicate_chunks(self):
        """
        检查不同文档之间是否存在完全相同的 Chunk。
        """

        chunks = self.db.execute(
            select(DocumentChunk)
        ).scalars().all()

        content_map = defaultdict(list)

        for chunk in chunks:
            normalized_content = chunk.content.strip()

            if normalized_content:
                content_map[normalized_content].append(
                    (chunk.document_id, chunk.chunk_index, chunk.id)
                )

        duplicates = {
            content: locations
            for content, locations in content_map.items()
            if len(locations) > 1
        }

        print("\n========== 完全重复 Chunk ==========")

        for content, locations in duplicates.items():
            print(f"\n重复位置: {locations}")
            print(f"内容预览: {content[:150]}")

        print(f"\n完全重复内容组数: {len(duplicates)}")

        self.assertIsNotNone(duplicates)


if __name__ == "__main__":
    unittest.main()