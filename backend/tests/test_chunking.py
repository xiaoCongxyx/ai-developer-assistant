import unittest

from app.services.chunking import split_text


def _unique_text(start: int, length: int) -> str:
    # 生成每个字都不同的文本，方便检查有没有丢字、重叠是否正确
    return "".join(chr(0x4E00 + start + i) for i in range(length))


class TestSplitText(unittest.TestCase):
    """锁住 RAG 切分的不变式：内容完整、重叠生效、长度不超限。"""

    def test_short_text_stays_one_chunk(self):
        # 90 > 100 - 20，但没超过 100，不该为了预留重叠而被拆开
        text = _unique_text(0, 90)
        self.assertEqual(split_text(text, chunk_size=100, chunk_overlap=20), [text])

    def test_merge_keeps_all_content(self):
        # 回归用例：修复前，短段落加长段落的组合会在合并时丢掉开头内容
        first = _unique_text(0, 10)
        second = _unique_text(100, 10)
        third = _unique_text(200, 125)
        text = f"{first}\n\n{second}\n{third}"

        joined = "".join(split_text(text, chunk_size=100, chunk_overlap=20))

        for char in first + second + third:
            self.assertIn(char, joined)

    def test_adjacent_chunks_overlap(self):
        chunks = split_text(_unique_text(0, 300), chunk_size=100, chunk_overlap=20)

        # 至少两块，否则下面的循环不会执行，测试会假通过
        self.assertGreater(len(chunks), 1)
        # zip 把相邻两块配成对
        for prev, curr in zip(chunks, chunks[1:]):
            self.assertEqual(curr[:20], prev[-20:])

    def test_chunks_do_not_exceed_size(self):
        text = "\n\n".join(_unique_text(i * 50, 30) for i in range(20))
        chunks = split_text(text, chunk_size=100, chunk_overlap=20)

        for chunk in chunks:
            self.assertLessEqual(len(chunk), 100)

    def test_zero_overlap(self):
        # 防止 current[-0:] 取到整串的切片陷阱
        text = _unique_text(0, 250)
        chunks = split_text(text, chunk_size=100, chunk_overlap=0)

        self.assertEqual("".join(chunks), text)

    def test_separators_are_preserved(self):
        # 覆盖段落、小数点、句号和代码缩进；重叠为 0 时拼回去应与原文一致
        text = (
            "安装说明。\n\n"
            "Use Python 3.12. Then run pip install -r requirements.txt.\n\n"
            "    app = FastAPI()\n    app.include_router(router)"
        )

        chunks = split_text(text, chunk_size=30, chunk_overlap=0)

        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), text)
