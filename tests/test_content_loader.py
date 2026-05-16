import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src.content_loader import build_review_context, inspect_input


class ContentLoaderTests(unittest.TestCase):
    def test_inspect_and_build_context_for_minimal_codio(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            input_dir = tmp_path / "inputassessment"
            content_dir = input_dir / ".guides" / "content"
            assessments_dir = input_dir / ".guides" / "assessments"
            content_dir.mkdir(parents=True)
            assessments_dir.mkdir(parents=True)

            (content_dir / "index.json").write_text(json.dumps({"order": ["Intro-1234"]}), encoding="utf-8")
            (content_dir / "Intro-1234.json").write_text(
                json.dumps({"title": "Intro", "contentType": "markdown", "files": []}),
                encoding="utf-8",
            )
            (content_dir / "Intro-1234.md").write_text("# Intro\n\nText\n\n{Check It!|assessment}(quiz-1)", encoding="utf-8")
            (assessments_dir / "quiz-1.json").write_text(
                json.dumps(
                    {
                        "type": "multiple-choice",
                        "taskId": "quiz-1",
                        "source": {
                            "name": "Quiz",
                            "instructions": "Pick one",
                            "answers": [{"answer": "A", "correct": True}],
                            "metadata": {"files": []},
                        },
                    }
                ),
                encoding="utf-8",
            )

            summary = inspect_input(input_dir)
            self.assertTrue(summary["has_codio_guides"])
            self.assertEqual(summary["content_pages"][0]["title"], "Intro")
            self.assertEqual(summary["assessments"][0]["task_id"], "quiz-1")

            context = build_review_context(input_dir, tmp_path / "runs" / "run_test", "run_test")
            self.assertTrue(context.context_path.exists())
            self.assertIn("Pick one", context.context_text)

            page_context = build_review_context(
                input_dir,
                tmp_path / "runs" / "run_page",
                "run_page",
                page_slug="Intro-1234",
            )
            self.assertIn("Page name: Intro", page_context.page_metadata_text)
            self.assertIn("# Intro", page_context.page_metadata_text)
            self.assertEqual(page_context.summary["context_mode"], "single_page")


if __name__ == "__main__":
    unittest.main()
