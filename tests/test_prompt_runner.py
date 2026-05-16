import unittest

from src.prompt_runner import _send_with_structured_output_fallback


class FakeOpenRouterClient:
    def __init__(self) -> None:
        self.calls = 0

    def chat_completion(self, body):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("OpenRouter request failed: HTTP 404: No endpoints found that can handle the requested parameters")
        return {"response": {"choices": [{"message": {"content": "{\"findings\": []}"}}]}}


class PromptRunnerTests(unittest.TestCase):
    def test_structured_output_fallback_retries_with_json_object(self) -> None:
        body = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "test", "strict": True, "schema": {"type": "object"}},
            },
            "provider": {"require_parameters": True},
            "metadata": {"prompt_id": "test_prompt"},
        }
        client = FakeOpenRouterClient()
        wrapper, fallback_body = _send_with_structured_output_fallback(client, body)  # type: ignore[arg-type]

        self.assertEqual(client.calls, 2)
        self.assertEqual(fallback_body["response_format"], {"type": "json_object"})
        self.assertNotIn("provider", fallback_body)
        self.assertIn("structured_output_fallback", wrapper)
        self.assertEqual(fallback_body["metadata"]["structured_output_fallback"], "json_schema_to_json_object")


if __name__ == "__main__":
    unittest.main()
