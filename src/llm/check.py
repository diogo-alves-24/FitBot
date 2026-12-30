"""Diagnóstico da ligação ao LLM: python -m src.llm.check"""
import json
import sys
import time
import urllib.request

from src.llm.base_provider import LLMError
from src.llm.factory import create_provider
from src.llm.structured_output import extract
from src.utils.config import Settings, load_settings


def check(settings: Settings) -> tuple[bool, list[str]]:
    lines = [f"Fornecedor configurado: {settings.llm_provider}"]
    if settings.llm_provider == "mock":
        return False, lines + ["FALHA: está em modo mock. Cria o .env com LLM_PROVIDER=ollama."]
    if settings.llm_provider == "ollama":
        try:
            url = settings.ollama_base_url.rstrip("/") + "/api/tags"
            with urllib.request.urlopen(url, timeout=5) as response:
                models = [m["name"] for m in json.load(response)["models"]]
        except (OSError, ValueError, KeyError):
            return False, lines + ["FALHA: o Ollama não responde. Abre a aplicação Ollama "
                                   "(ou corre `ollama serve`)."]
        model = settings.llm_model or "qwen3.5:4b"
        lines.append(f"OK: o Ollama está a correr. Modelos: {', '.join(models) or 'nenhum'}")
        if model not in models and f"{model}:latest" not in models:
            return False, lines + [f"FALHA: falta o modelo. Corre `ollama pull {model}`."]
    try:
        provider = create_provider(settings)
        start = time.perf_counter()
        result = extract(provider, [{"role": "user", "content": "Quero ganhar massa muscular"}],
                         "{}")
    except (LLMError, ValueError) as exc:
        return False, lines + [f"FALHA: o modelo não respondeu corretamente ({exc})."]
    goal = result.slot_updates.get("training_goal")
    lines.append(f"OK: JSON válido em {time.perf_counter() - start:.1f} s.")
    if goal != "hypertrophy":
        return False, lines + [f"AVISO: o modelo interpretou mal o objetivo (obtive: {goal})."]
    return True, lines + ["OK: frase de teste bem interpretada. O LLM está a funcionar."]


if __name__ == "__main__":
    ok, report = check(load_settings())
    print("\n".join(report))
    sys.exit(0 if ok else 1)
