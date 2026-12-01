from io import BytesIO
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vision import AIProviderError, VisionAnalyzer


class VisionResultTests(unittest.TestCase):
    def test_normalizes_defect_and_keeps_valid_bounding_box(self):
        result = VisionAnalyzer._validate_result(
            '{"detections":[{"defect_class":"Broken Stitch","confidence":0.92345,'
            '"bounding_box":{"x":2,"y":3,"width":14,"height":9}}],"summary":"Broken stitch"}'
        )

        self.assertEqual(result["detections"][0]["defect_class"], "broken_stitch")
        self.assertEqual(result["detections"][0]["confidence"], 0.9235)
        self.assertEqual(result["detections"][0]["bounding_box"]["width"], 14)

    def test_empty_detection_list_is_a_valid_pass_result(self):
        result = VisionAnalyzer._validate_result('{"detections":[],"summary":"No visible defect"}')

        self.assertEqual(result["detections"], [])

    def test_rejects_out_of_range_confidence(self):
        with self.assertRaisesRegex(RuntimeError, "between 0 and 1"):
            VisionAnalyzer._validate_result(
                '{"detections":[{"defect_class":"hole","confidence":1.2}],"summary":"Hole"}'
            )

    def test_rejects_partial_or_invalid_bounding_box(self):
        with self.assertRaisesRegex(RuntimeError, "bounding_box.width"):
            VisionAnalyzer._validate_result(
                '{"detections":[{"defect_class":"hole","confidence":0.8,'
                '"bounding_box":{"x":0,"y":0,"width":0,"height":4}}],"summary":"Hole"}'
            )

    def test_rejects_non_json_model_output(self):
        with self.assertRaisesRegex(RuntimeError, "valid JSON"):
            VisionAnalyzer._validate_result("analysis unavailable")

    def test_maps_exhausted_provider_credits_to_actionable_error(self):
        error = HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=BytesIO(
                b'{"error":{"type":"insufficient_quota",'
                b'"code":"credit_balance_exhausted"}}'
            ),
        )

        with error:
            mapped = VisionAnalyzer._provider_error(error)

        self.assertIsInstance(mapped, AIProviderError)
        self.assertEqual(mapped.code, "AI_QUOTA_EXCEEDED")
        self.assertEqual(mapped.status_code, 503)
        self.assertEqual(mapped.provider_code, "credit_balance_exhausted")
        self.assertNotIn("credit_balance_exhausted", mapped.public_message)


if __name__ == "__main__":
    unittest.main()
