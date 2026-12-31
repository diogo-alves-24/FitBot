"""Carregamento, validação e análise de cobertura do dataset de exercícios."""
import json
import unicodedata
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from src.models.exercise import Equipment, Exercise, Location
from src.utils.config import DATA_DIR

DEFAULT_DATASET = DATA_DIR / "exercises.json"


class DatasetError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Dataset inválido:\n- " + "\n- ".join(errors))


def normalize(text: str) -> str:
    """Minúsculas, sem acentos nem espaços repetidos, para comparar nomes."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.replace("-", " ").split())


def parse_dataset(records: list[dict]) -> list[Exercise]:
    """Valida todos os registos e reporta todos os erros de uma só vez."""
    if not isinstance(records, list) or not records:
        raise DatasetError(["esperava uma lista não vazia"])
    errors: list[str] = []
    exercises: list[Exercise] = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append(f"#{index}: registo inválido")
            continue
        try:
            exercises.append(Exercise.model_validate(record))
        except ValidationError as exc:
            label = record.get("id", f"#{index}")
            errors += [f"{label}: {'.'.join(map(str, e['loc']))} {e['msg']}" for e in exc.errors()]

    counts = Counter(e.id for e in exercises)
    catalog = {e.id: e for e in exercises}
    errors += [f"id duplicado: {i}" for i, n in counts.items() if n > 1]

    known_ids = set(counts)
    owners: dict[str, str] = {}
    for ex in exercises:
        for ref in ex.alternatives:
            if ref == ex.id or ref not in known_ids:
                errors.append(f"{ex.id}: referência inválida em alternatives: {ref}")
            elif catalog[ref].primary_muscle != ex.primary_muscle:
                errors.append(f"{ex.id}: alternativa {ref} muda o músculo principal")
        for term in (ex.name.pt_PT, ex.name.en, ex.name.es, *ex.aliases):
            key = normalize(term)
            owner = owners.setdefault(key, ex.id)
            if owner != ex.id:
                errors.append(f"nome ambíguo '{term}': {owner} e {ex.id}")

    if errors:
        raise DatasetError(errors)
    return exercises


def load_exercises(path: Path = DEFAULT_DATASET) -> list[Exercise]:
    return parse_dataset(json.loads(path.read_text(encoding="utf-8")))


def coverage_report(exercises: list[Exercise]) -> dict[str, dict[str, int]]:
    """Exercícios por padrão de movimento em cada local, para detetar lacunas."""
    report = {}
    for location in Location:
        usable = [e for e in exercises if location in e.compatible_locations]
        if location == Location.HOME_NO_EQUIPMENT:
            usable = [e for e in usable if e.is_performable_with(set())]
        report[location.value] = dict(sorted(Counter(e.movement_pattern.value for e in usable).items()))
    return report


if __name__ == "__main__":
    data = load_exercises()
    print(f"Dataset válido: {len(data)} exercícios, {len(Equipment)} tipos de equipamento.")
    print("Estado da revisão:", dict(Counter(e.review_status for e in data)))
    print("Sem fonte:", ", ".join(e.id for e in data if not e.source) or "nenhum")
    for place, patterns in coverage_report(data).items():
        print(f"{place}: {patterns}")
