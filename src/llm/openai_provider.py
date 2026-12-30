from src.llm.base_provider import LLMError, LLMProvider, post_json


class OpenAIProvider(LLMProvider):
    """Qualquer API compatível com /chat/completions."""

    def __init__(self, model: str, api_key: str, base_url: str | None = None):
        self.model, self.api_key = model, api_key
        self.url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"

    def complete(self, system, messages, schema=None):
        payload = {"model": self.model,
                   "messages": [{"role": "system", "content": system}, *messages]}
        if schema:
            payload["response_format"] = {"type": "json_object"}
        try:
            data = post_json(self.url, payload, {"Authorization": f"Bearer {self.api_key}"})
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise LLMError("conteúdo inválido da API")
            return content
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("resposta inesperada da API") from exc
