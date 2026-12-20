"""CHUNK_SIZE / CHUNK_OVERLAP 启动期跨字段校验。"""

import unittest

from pydantic import ValidationError

from app.core.config import Settings


def _base_kwargs(**overrides):
    # 只测切分关系；其它必填给占位，不连真实服务
    data = {
        "llm_api_key": "ci",
        "llm_base_url": "https://example.com/v1",
        "llm_model": "ci-model",
        "embedding_model": "ci-embedding",
        "SECRET_KEY": "ci-secret",
        "CHUNK_SIZE": 500,
        "CHUNK_OVERLAP": 100,
    }
    data.update(overrides)
    return data


class TestSettingsChunkValidation(unittest.TestCase):
    def test_valid_chunk_params(self):
        s = Settings(**_base_kwargs())
        self.assertEqual(s.CHUNK_SIZE, 500)
        self.assertEqual(s.CHUNK_OVERLAP, 100)

    def test_overlap_must_be_less_than_size(self):
        with self.assertRaises(ValidationError):
            Settings(**_base_kwargs(CHUNK_SIZE=100, CHUNK_OVERLAP=100))

    def test_chunk_size_must_be_positive(self):
        with self.assertRaises(ValidationError):
            Settings(**_base_kwargs(CHUNK_SIZE=0, CHUNK_OVERLAP=0))
