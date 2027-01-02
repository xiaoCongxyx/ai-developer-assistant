import unittest
from types import SimpleNamespace

from evaluate_retrieval import (
    compare_case_hits,
    find_missing_expected_documents,
    hit_at_k,
    parse_knowledge_base_id,
)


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


class TestHitAtK(unittest.TestCase):
    def test_hits_when_expected_document_is_in_top_k(self):
        results = [
            SimpleNamespace(document_name="other.md"),
            SimpleNamespace(document_name="guide.md"),
        ]
        self.assertTrue(hit_at_k(results, "guide.md"))

    def test_misses_when_expected_document_is_absent(self):
        results = [SimpleNamespace(document_name="other.md")]
        self.assertFalse(hit_at_k(results, "guide.md"))

    def test_empty_expected_document_is_a_miss(self):
        results = [SimpleNamespace(document_name="guide.md")]
        self.assertFalse(hit_at_k(results, "  "))


class TestFindMissingExpectedDocuments(unittest.TestCase):
    def test_returns_names_absent_from_knowledge_base(self):
        missing = find_missing_expected_documents(
            ["guide.md", "missing.md"],
            ["guide.md", "other.md"],
        )
        self.assertEqual(missing, ["missing.md"])

    def test_placeholder_counts_as_missing(self):
        missing = find_missing_expected_documents(
            ["请改成知识库里的真实文件名"],
            ["guide.md"],
        )
        self.assertEqual(missing, ["请改成知识库里的真实文件名"])

    def test_returns_empty_when_all_labels_exist(self):
        missing = find_missing_expected_documents(
            ["guide.md"],
            ["guide.md", "other.md"],
        )
        self.assertEqual(missing, [])


class TestCompareCaseHits(unittest.TestCase):
    def test_returns_questions_whose_hit_changed(self):
        previous = [
            {"question": "q1", "hit": True},
            {"question": "q2", "hit": True},
        ]
        current = [
            {"question": "q1", "hit": True},
            {"question": "q2", "hit": False},
        ]
        self.assertEqual(compare_case_hits(previous, current), ["q2"])

    def test_returns_empty_when_hits_match(self):
        cases = [{"question": "q1", "hit": True}]
        self.assertEqual(compare_case_hits(cases, cases), [])

