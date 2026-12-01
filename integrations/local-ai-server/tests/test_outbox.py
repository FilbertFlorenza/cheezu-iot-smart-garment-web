import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from outbox import InspectionOutbox


class InspectionOutboxTests(unittest.TestCase):
    def test_persists_pending_inspection_and_removes_delivered_item(self):
        with tempfile.TemporaryDirectory() as directory:
            outbox = InspectionOutbox(Path(directory) / "outbox.sqlite3")
            payload = {"inspection_id": "id-1", "detections": []}
            image = b"\xff\xd8\xffjpeg"

            outbox.enqueue("id-1", payload, image)
            pending = outbox.claim_due()

            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0].inspection_id, "id-1")
            self.assertEqual(pending[0].payload, payload)
            self.assertEqual(pending[0].image, image)

            outbox.mark_delivered("id-1")

            self.assertEqual(outbox.claim_due(), [])


if __name__ == "__main__":
    unittest.main()
