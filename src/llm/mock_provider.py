from src.llm.base_provider import LLMError, LLMProvider


class MockProvider(LLMProvider):
    """Respostas pré-definidas, para testes. Sem respostas, comporta-se como indisponível
    e o diálogo usa o interpretador por regras."""

    def __init__(self, responses: list[str] | None = None):
        self.responses = list(responses or [])
        self.calls: list[tuple] = []

    def complete(self, system, messages, schema=None):
        self.calls.append((system, list(messages), schema))
        if not self.responses:
            raise LLMError("sem LLM")
        return self.responses.pop(0)
