import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import DashboardClient


class DashboardMultipartTests(unittest.TestCase):
    def test_multipart_contains_payload_and_jpeg_image(self):
        boundary = "test-boundary"
        payload = {"inspection_id": "id-1", "detections": []}
        image = b"\xff\xd8\xffjpeg"

        body = DashboardClient._multipart(boundary, payload, image)

        self.assertIn(b'name="payload"', body)
        self.assertIn(json.dumps(payload, separators=(",", ":")).encode(), body)
        self.assertIn(b'name="image"; filename="inspection.jpg"', body)
        self.assertIn(b"Content-Type: image/jpeg\r\n\r\n" + image, body)
        self.assertTrue(body.endswith(b"--test-boundary--\r\n"))


if __name__ == "__main__":
    unittest.main()
