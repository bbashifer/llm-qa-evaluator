import unittest

from src.dedupe import find_duplicate_groups, similarity


class DedupeTests(unittest.TestCase):
    def test_similarity_detects_overlap(self) -> None:
        self.assertGreater(similarity("wrong answer key in assessment", "assessment has wrong answer key"), 0.5)

    def test_find_duplicate_groups(self) -> None:
        findings = [
            {"finding_id": "a", "title": "Wrong answer key", "location": "quiz", "recommendation": "Fix answer"},
            {"finding_id": "b", "title": "Wrong answer key in quiz", "location": "quiz", "recommendation": "Fix answer"},
            {"finding_id": "c", "title": "Screenshot missing", "location": "lesson", "recommendation": "Add image"},
        ]
        groups = find_duplicate_groups(findings, threshold=0.5)
        self.assertEqual(groups["a"], groups["b"])
        self.assertNotIn("c", groups)


if __name__ == "__main__":
    unittest.main()
