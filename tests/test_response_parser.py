import unittest

from src.response_parser import parse_findings


class ResponseParserTests(unittest.TestCase):
    def test_parse_findings_from_json_fence(self) -> None:
        text = """```json
{"findings":[{"title":"Issue","category":"clarity"}]}
```"""
        findings, error = parse_findings(text)
        self.assertIsNone(error)
        self.assertEqual(findings[0]["title"], "Issue")

    def test_parse_findings_reports_error_for_text(self) -> None:
        findings, error = parse_findings("I found one issue but did not return JSON.")
        self.assertEqual(findings, [])
        self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
