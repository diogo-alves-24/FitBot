"""Atualização do perfil (DST): aplica o resultado do NLU sem perder o que já se sabia."""
from pydantic import ValidationError

from src.models.conversation import NLUResult
from src.models.exercise import Equipment, Exercise, Location
from src.models.user_profile import UserProfile
from src.services.exercise_service import normalize

APPEND = ("preferred_exercises", "excluded_exercises", "priority_muscle_groups",
          "training_preferences")


def _singular(text: str) -> str:
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in normalize(text).split())


def resolve_exercise(term: str, exercises: list[Exercise]) -> tuple[list[str], list[str]]:
    """Devolve (correspondências exatas, família). "supino" abrange todos os supinos."""
    wanted = _singular(term)
    exact, family = [], []
    for e in exercises:
        names = [e.name.pt_PT, e.name.en, e.name.es, *e.aliases]
        if e.id == term or any(_singular(n) == wanted for n in names):
            exact.append(e.id)
        if e.id in exact or any(_singular(n).startswith(wanted + " ") for n in names[:3]):
            family.append(e.id)
    return exact, family


def apply(profile: UserProfile, nlu: NLUResult,
          exercises: list[Exercise]) -> tuple[UserProfile, list[str]]:
    """Devolve o novo perfil e os problemas (campos ou nomes que não foi possível aplicar)."""
    updates, removals = dict(nlu.slot_updates), dict(nlu.list_removals)
    problems = []
    for source, is_update in ((updates, True), (removals, False)):
        for field in ("preferred_exercises", "excluded_exercises"):
            if field not in source:
                continue
            ids = []
            for term in source[field]:
                exact, family = resolve_exercise(str(term), exercises)
                # Excluir ou deixar de excluir abrange a família; preferir exige um só.
                found = family if field == "excluded_exercises" else exact
                if not found:
                    problems.append(str(term))
                ids += found
            source[field] = ids

    data = profile.model_dump()
    for field in nlu.slot_removals:
        data[field] = UserProfile.model_fields[field].get_default(call_default_factory=True)

    location = updates.get("training_location")
    if location and location != data["training_location"]:
        data["training_location"], data["available_equipment"] = location, None
    if "available_days" in updates and "sessions_per_week" not in updates:
        data["sessions_per_week"] = None
    if "sessions_per_week" in updates and "available_days" not in updates:
        count = updates["sessions_per_week"]
        if isinstance(count, int) and len(data["available_days"]) < count:
            data["available_days"] = []

    for field, value in updates.items():
        candidate = dict(data)
        if field in APPEND and isinstance(value, list):
            value = data[field] + value
            opposite = {"excluded_exercises": "preferred_exercises",
                        "preferred_exercises": "excluded_exercises"}.get(field)
            if opposite:
                candidate[opposite] = [i for i in data[opposite] if i not in value]
        candidate[field] = value
        try:  # um campo inválido não impede os restantes
            data = UserProfile.model_validate(candidate).model_dump()
        except ValidationError:
            problems.append(field)

    for field, items in removals.items():
        current = data[field]
        if field == "available_equipment" and current is None:
            current = list(Equipment) if data["training_location"] == Location.FULL_GYM else []
        if isinstance(current, list):
            data[field] = [i for i in current if i not in items]
    return UserProfile.model_validate(data), problems
