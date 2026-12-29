import unittest

from evaluate_retrieval import parse_knowledge_base_id


class TestParseKnowledgeBaseId(unittest.TestCase):
    def test_reads_positive_id(self):
        self.assertEqual(parse_knowledge_base_id(["evaluate_retrieval.py", "14"]), 14)

    def test_missing_id_exits(self):
        with self.assertRaises(SystemExit):
            parse_knowledge_base_id(["evaluate_retrieval.py"])

    def test_non_integer_exits(self):
        with self.assertRaises(SystemExit):
            parse_knowledge_base_id(["evaluate_retrieval.py", "abc"])

    def test_non_positive_id_exits(self):
        with self.assertRaises(SystemExit):
            parse_knowledge_base_id(["evaluate_retrieval.py", "0"])
