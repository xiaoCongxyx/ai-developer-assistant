import unittest

from tests.test_retrieval_dedup_analysis import parse_eval_knowledge_base_id


class TestParseEvalKnowledgeBaseId(unittest.TestCase):
    def test_missing_value_returns_none(self):
        self.assertIsNone(parse_eval_knowledge_base_id(""))

    def test_reads_positive_id(self):
        self.assertEqual(parse_eval_knowledge_base_id("14"), 14)

    def test_rejects_non_integer(self):
        with self.assertRaises(ValueError):
            parse_eval_knowledge_base_id("abc")

    def test_rejects_non_positive(self):
        with self.assertRaises(ValueError):
            parse_eval_knowledge_base_id("0")
