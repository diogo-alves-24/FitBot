"""Interface comum dos fornecedores de LLM e transporte HTTP."""
import json
import urllib.request
from abc import ABC, abstractmethod


class LLMError(Exception):
    """Fornecedor indisponível, timeout ou resposta inutilizável."""


class LLMProvider(ABC):
    @abstractmethod
    def complete(self, system: str, messages: list[dict], schema: dict | None = None) -> str:
        """Devolve o texto da resposta. Com `schema`, pede JSON."""


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: float = 60) -> dict:
    request = urllib.request.Request(
        url, json.dumps(payload).encode(), {"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError) as exc:  # inclui URLError, HTTPError e timeouts
        raise LLMError(f"falha ao contactar o LLM: {type(exc).__name__}") from exc
