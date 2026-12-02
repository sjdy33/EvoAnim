from dataclasses import dataclass
import os
from typing import Any
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class ChatEndpoint:
    url: str
    model: str
    key_env: str
    timeout: float

    def complete(self, messages: list[dict[str, Any]], **options: Any) -> str:
        endpoint = urlsplit(self.url)
        if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or not self.model:
            raise ValueError("Configure a chat completions URL and model")
        key = os.environ.get(self.key_env)
        headers = {"Authorization": f"Bearer {key}"} if key else None
        # Bypass proxy discovery on loopback so an offline server works behind a corporate proxy.
        local = endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
        with httpx.Client(timeout=self.timeout, trust_env=not local) as client:
            response = client.post(self.url, headers=headers, json={
                "model": self.model, "messages": messages, "stream": False, **options,
            })
            if response.is_error:
                code = ""
                try:
                    code = str(response.json()["error"]["code"])
                except (ValueError, KeyError, TypeError):
                    pass
                suffix = f" (provider code {code})" if 3 <= len(code) <= 8 and code.isdecimal() else ""
                raise ValueError(f"Chat endpoint returned HTTP {response.status_code}{suffix}")
            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as error:
                raise ValueError("Chat endpoint returned an invalid completion envelope") from error
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Chat endpoint returned empty content")
        return content
