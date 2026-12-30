"""Extração estruturada com validação Pydantic e uma nova tentativa."""
import json

from pydantic import ValidationError

from src.llm.base_provider import LLMError, LLMProvider
from src.llm.prompts import NLU_SYSTEM
from src.models.conversation import NLUResult


def parse_nlu(text: str) -> NLUResult:
    start, end = text.find("{"), text.rfind("}")  # tolera blocos ``` e texto à volta
    if start < 0 or end < start:
        raise ValueError("sem JSON")
    return NLUResult.model_validate(json.loads(text[start:end + 1]))


def extract(provider: LLMProvider, messages: list[dict], context: str,
            attempts: int = 2) -> NLUResult:
    system = f"{NLU_SYSTEM}\nEstado atual: {context}"
    conversation = list(messages)
    schema = NLUResult.model_json_schema()
    schema["required"] = ["intents", "slot_updates"]
    for _ in range(attempts):
        text = provider.complete(system, conversation, schema)
        try:
            return parse_nlu(text)
        except (ValueError, ValidationError) as exc:
            conversation += [{"role": "assistant", "content": text},
                             {"role": "user", "content": f"JSON inválido ({str(exc)[:200]}). "
                                                         "Devolve só o JSON corrigido."}]
    raise LLMError("o LLM não devolveu JSON válido")
