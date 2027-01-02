import unittest
from unittest.mock import MagicMock, patch

from app.constants.document import DocumentStatus
from app.worker.document_worker import ensure_failed_before_dead_letter


class TestEnsureFailedBeforeDeadLetter(unittest.TestCase):
    @patch("app.worker.document_worker.SessionLocal")
    def test_noop_when_document_missing(self, mock_session_local: MagicMock):
        db = MagicMock()
        db.get.return_value = None
        mock_session_local.return_value.__enter__.return_value = db

        result = ensure_failed_before_dead_letter(99, "boom")
        db.commit.assert_not_called()
        self.assertEqual(
            result,
            {"final_status": None, "error_message": None},
        )

    @patch("app.worker.document_worker.mark_document_failed")
    @patch("app.worker.document_worker.SessionLocal")
    def test_marks_processing_as_failed(
        self,
        mock_session_local: MagicMock,
        mock_mark_failed: MagicMock,
    ):
        db = MagicMock()
        doc = MagicMock()
        doc.status = DocumentStatus.PROCESSING.value
        doc.error_message = ""
        db.get.return_value = doc
        mock_session_local.return_value.__enter__.return_value = db

        def _mark(_db, document, error_message):
            document.status = DocumentStatus.FAILED.value
            document.error_message = error_message

        mock_mark_failed.side_effect = _mark

        result = ensure_failed_before_dead_letter(1, "timeout")

        mock_mark_failed.assert_called_once()
        self.assertEqual(mock_mark_failed.call_args.kwargs["error_message"], "timeout")
        self.assertEqual(
            result,
            {
                "final_status": DocumentStatus.FAILED.value,
                "error_message": "timeout",
            },
        )

    @patch("app.worker.document_worker.mark_document_failed")
    @patch("app.worker.document_worker.SessionLocal")
    def test_fills_empty_error_when_already_failed(
        self,
        mock_session_local: MagicMock,
        mock_mark_failed: MagicMock,
    ):
        db = MagicMock()
        doc = MagicMock()
        doc.status = DocumentStatus.FAILED.value
        doc.error_message = ""
        db.get.return_value = doc
        mock_session_local.return_value.__enter__.return_value = db

        result = ensure_failed_before_dead_letter(1, "later message")

        mock_mark_failed.assert_not_called()
        self.assertEqual(doc.error_message, "later message")
        db.commit.assert_called_once()
        self.assertEqual(
            result,
            {
                "final_status": DocumentStatus.FAILED.value,
                "error_message": "later message",
            },
        )
