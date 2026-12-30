"""Carregamento e validação das regras de treino e dos pesos."""
import json
import math
from pathlib import Path

from src.utils.config import DATA_DIR

COMPONENTS = ("goal_compatibility", "muscle_coverage", "experience_compatibility",
              "user_preferences", "exercise_variety", "time_efficiency", "equipment_preference")


def load_rules(path: Path = DATA_DIR / "training_rules.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_weights(weights: dict) -> dict:
    """Pesos não negativos que somam 1, para a pontuação final ficar entre 0 e 1."""
    if set(weights) != set(COMPONENTS):
        raise ValueError("os pesos têm de cobrir exatamente os componentes: " + ", ".join(COMPONENTS))
    if any(w < 0 for w in weights.values()) or not math.isclose(sum(weights.values()), 1.0):
        raise ValueError("os pesos têm de ser não negativos e somar 1")
    return weights


def load_weights(path: Path = DATA_DIR / "scoring_weights.json") -> dict:
    return validate_weights(json.loads(path.read_text(encoding="utf-8")))
