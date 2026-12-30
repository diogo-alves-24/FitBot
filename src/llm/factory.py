from src.llm.base_provider import LLMProvider
from src.llm.mock_provider import MockProvider
from src.llm.ollama_provider import OllamaProvider
from src.llm.openai_provider import OpenAIProvider
from src.utils.config import Settings


def create_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "ollama":
        return OllamaProvider(settings.llm_model or "qwen3.5:4b", settings.ollama_base_url)
    if settings.llm_provider == "openai":
        if not (settings.openai_api_key and settings.llm_model):
            raise ValueError("definir OPENAI_API_KEY e LLM_MODEL")
        return OpenAIProvider(settings.llm_model, settings.openai_api_key.get_secret_value(),
                              settings.openai_base_url)
    return MockProvider()
