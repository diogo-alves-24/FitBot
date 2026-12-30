"""Configuração lida de variáveis de ambiente (e de um .env opcional)."""
import os
from pathlib import Path
from typing import Literal, Mapping

from dotenv import load_dotenv
from pydantic import BaseModel, SecretStr

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"


class Settings(BaseModel):
    llm_provider: Literal["mock", "ollama", "openai"] = "mock"
    llm_model: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Variáveis vazias contam como não definidas."""
    if env is None:
        load_dotenv(ROOT_DIR / ".env")
        env = os.environ
    values = {name: env[name.upper()] for name in Settings.model_fields if env.get(name.upper())}
    return Settings(**values)
