"""文档状态机：死信重放依赖 processing/failed/completed → pending。"""

import unittest

from app.constants.document import DocumentStatus
from app.services.document_status import DocumentStatusTransition


class TestDocumentStatusTransition(unittest.TestCase):
    def test_failed_to_pending(self):
        self.assertEqual(
            DocumentStatusTransition.transition(
                DocumentStatus.FAILED,
                DocumentStatus.PENDING,
            ),
            DocumentStatus.PENDING,
        )

    def test_processing_to_pending_for_dead_letter_recovery(self):
        self.assertEqual(
            DocumentStatusTransition.transition(
                DocumentStatus.PROCESSING,
                DocumentStatus.PENDING,
            ),
            DocumentStatus.PENDING,
        )

    def test_completed_to_pending_for_reprocess(self):
        self.assertEqual(
            DocumentStatusTransition.transition(
                DocumentStatus.COMPLETED,
                DocumentStatus.PENDING,
            ),
            DocumentStatus.PENDING,
        )

    def test_pending_to_completed_still_illegal(self):
        with self.assertRaises(ValueError):
            DocumentStatusTransition.transition(
                DocumentStatus.PENDING,
                DocumentStatus.COMPLETED,
            )
