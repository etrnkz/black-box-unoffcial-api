from typing import Optional

import httpx

from .models import CodeGenerationResponse


class CodeGen:
    BASE_URL = "https://enterprise.blackbox.ai/v1"

    def __init__(self, client: httpx.Client, api_key: Optional[str] = None):
        self._client = client
        self._api_key = api_key

    def _headers(self) -> dict:
        h = {"content-type": "application/json"}
        if self._api_key:
            h["authorization"] = f"Bearer {self._api_key}"
        return h

    def generate(
        self,
        prompt: str,
        language: Optional[str] = None,
        context: Optional[str] = None,
    ) -> CodeGenerationResponse:
        system = "You are a code generation assistant."
        if language:
            system += f" Generate code in {language}."
        if context:
            system += f" Context: {context}"

        body = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "model": "blackbox",
        }

        resp = self._client.post(
            f"{self.BASE_URL}/chat/completions",
            headers=self._headers(),
            json=body,
        )
        resp.raise_for_status()
        raw = resp.json()
        data = raw if isinstance(raw, dict) else {}

        content = ""
        choices = data.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                content = msg["content"]

        return CodeGenerationResponse(
            code=content,
            language=language or "",
        )
