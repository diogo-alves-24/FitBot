from src.llm.base_provider import LLMError, LLMProvider, post_json


class OllamaProvider(LLMProvider):
    def __init__(self, model: str, base_url: str):
        self.model, self.url = model, base_url.rstrip("/") + "/api/chat"

    def complete(self, system, messages, schema=None):
        # Sem "thinking": mais rápido. Se o Ollama ignorar `format`, a validação trata disso.
        payload = {"model": self.model, "stream": False, "think": False,
                   "options": {"temperature": 0},
                   "messages": [{"role": "system", "content": system}, *messages]}
        if schema:
            payload["format"] = schema
        try:
            content = post_json(self.url, payload, timeout=120)["message"]["content"]
            if not isinstance(content, str):
                raise LLMError("conteúdo inválido do Ollama")
            return content
        except (KeyError, TypeError) as exc:
            raise LLMError("resposta inesperada do Ollama") from exc
