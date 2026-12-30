"""Verificações de segurança por regras, independentes do LLM (e executadas antes dele)."""
import re

from src.services.exercise_service import normalize

NEGATED = r"\b(sem|nao tenho|nao sinto|nenhuma?) (qualquer )?(dor|dores|lesao|lesoes)\b"
HEALTH = (r"\b(dor|dores|doi|doem|lesao|lesoes|lesionei|lesionad[oa]|cirurgia|operad[oa]|gravida|"
          r"gravidez|hernia|fratura|tendinite|cardiac[oa]|hipertensao|diabetes|reabilitacao|"
          r"fisioterapia|tonturas|desmai\w+)\b")
OUT_OF_SCOPE = r"\b(dietas?|suplement\w*|creatina|esteroides?|anabolizantes|medicament\w*)\b"


def check(message: str) -> str | None:
    """Devolve "health", "minor", "out_of_scope" ou None."""
    text = normalize(message)
    if re.search(HEALTH, re.sub(NEGATED, " ", text)):
        return "health"
    age = re.search(r"\btenho (\d{1,2}) anos\b(?! de)", text)
    if age and int(age.group(1)) < 18:
        return "minor"
    return "out_of_scope" if re.search(OUT_OF_SCOPE, text) else None
