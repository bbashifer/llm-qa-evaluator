from __future__ import annotations

import os
import time
from typing import Any

from .utils import load_env_file, utc_now_iso


OPENROUTER_CHAT_COMPLETIONS_URL = "https://openrouter.ai/api/v1/chat/completions"
TRANSIENT_STATUSES = {408, 409, 425, 429, 500, 502, 503, 504}


class OpenRouterClient:
    def __init__(self, api_key: str | None = None, timeout_seconds: int = 120, retries: int = 3) -> None:
        load_env_file()
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.retries = retries

    def chat_completion(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            import requests
        except ImportError as exc:
            raise RuntimeError("requests is required for real OpenRouter runs. Install it with: pip install -r requirements.txt") from exc

        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set. Create .env or export the variable before a real run.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-OpenRouter-Experimental-Metadata": "enabled",
        }
        site_url = os.environ.get("OPENROUTER_SITE_URL")
        app_title = os.environ.get("OPENROUTER_APP_TITLE")
        if site_url:
            headers["HTTP-Referer"] = site_url
        if app_title:
            headers["X-OpenRouter-Title"] = app_title

        last_error: str | None = None
        for attempt in range(1, self.retries + 1):
            started_at = utc_now_iso()
            try:
                response = requests.post(
                    OPENROUTER_CHAT_COMPLETIONS_URL,
                    headers=headers,
                    json=body,
                    timeout=self.timeout_seconds,
                )
            except requests.RequestException as exc:
                last_error = str(exc)
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 20))
                    continue
                raise RuntimeError(f"OpenRouter request failed after {attempt} attempts: {last_error}") from exc

            response_text = response.text
            try:
                payload: Any = response.json()
            except ValueError:
                payload = {"raw_text": response_text}

            result = {
                "status_code": response.status_code,
                "requested_at": started_at,
                "received_at": utc_now_iso(),
                "response": payload,
            }
            if response.status_code < 400:
                return result
            last_error = f"HTTP {response.status_code}: {response_text[:500]}"
            if response.status_code in TRANSIENT_STATUSES and attempt < self.retries:
                retry_after = response.headers.get("Retry-After")
                sleep_seconds = int(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 30)
                time.sleep(sleep_seconds)
                continue
            raise RuntimeError(f"OpenRouter request failed: {last_error}")
        raise RuntimeError(f"OpenRouter request failed: {last_error or 'unknown error'}")
