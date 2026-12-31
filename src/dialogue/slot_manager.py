"""Atualização do perfil (DST): aplica o resultado do NLU sem perder o que já se sabia."""
from pydantic import ValidationError

from src.models.conversation import NLUResult
from src.models.exercise import Equipment, Exercise, Location
from src.models.user_profile import UserProfile
from src.services.exercise_service import normalize

APPEND = ("preferred_exercises", "excluded_exercises", "priority_muscle_groups",
          "training_preferences")


def _singular(text: str) -> str:
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in normalize(text).strip(" .!?,;:").split())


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
    updates, removals = nlu.slot_updates.changes(), dict(nlu.list_removals)
    problems = list(nlu.slot_updates._invalid)
    for field in nlu.ambiguous_fields if nlu.requires_clarification else ():
        updates.pop(field, None)
        removals.pop(field, None)
    # "cardio" é um tipo de treino, não o nome de um exercício.
    if updates.get("cardio_minutes"):
        updates["training_preferences"] = list(updates.get("training_preferences") or []) + ["cardio"]
    preferred = updates.get("preferred_exercises")
    if isinstance(preferred, list) and any(normalize(str(t)) == "cardio" for t in preferred):
        updates["preferred_exercises"] = [t for t in preferred if normalize(str(t)) != "cardio"]
        updates["training_preferences"] = list(updates.get("training_preferences") or []) + ["cardio"]
    if ("cardio" in updates.get("training_preferences", [])
            and "cardio" not in updates.get("excluded_exercises", [])):
        cardio_ids = {e.id for e in exercises if e.exercise_type == "cardio"}
        if cardio_ids <= set(profile.excluded_exercises):
            removals["excluded_exercises"] = sorted(cardio_ids | set(removals.get("excluded_exercises", [])))
    for source in (updates, removals):
        excluded = source.get("excluded_exercises")
        if isinstance(excluded, list) and any(normalize(str(t)) == "cardio" for t in excluded):
            source["excluded_exercises"] = [t for t in excluded if normalize(str(t)) != "cardio"] \
                + [e.id for e in exercises if e.movement_pattern == "cardio"]
            if source is updates:
                removals["training_preferences"] = ["cardio"]
    if "cardio" in removals.get("training_preferences", []) or "training_preferences" in nlu.slot_removals:
        updates["cardio_minutes"] = None
    for source in (updates, removals):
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

    # Validar os campos dependentes em conjunto, sem alterar o perfil original.
    data = profile.model_dump()
    for field in nlu.slot_removals:
        if not (nlu.requires_clarification and field in nlu.ambiguous_fields):
            updates[field] = UserProfile.model_fields[field].get_default(call_default_factory=True)

    groups = [("training_location", "available_equipment"),
              ("sessions_per_week", "available_days"),
              ("preferred_exercises", "excluded_exercises")]
    grouped = {field for group in groups for field in group}
    groups.extend((field,) for field in sorted((updates.keys() | removals.keys()) - grouped))
    removals = {k: v for k, v in removals.items() if v}
    for group in groups:
        touched = set(group) & (updates.keys() | removals.keys())
        if not touched or set(group).intersection(nlu.slot_updates._invalid):
            continue
        candidate = dict(data)
        if "training_location" in touched and updates["training_location"] != data["training_location"]:
            candidate["available_equipment"] = None
        if "available_days" in updates and "sessions_per_week" not in updates:
            candidate["sessions_per_week"] = None
        if "sessions_per_week" in updates and "available_days" not in updates:
            if (updates["sessions_per_week"] or 0) > len(data["available_days"]):
                candidate["available_days"] = []
        for field in group:
            if field in updates:
                value = updates[field]
                if field in APPEND and field not in nlu.slot_removals:
                    value = data[field] + value
                candidate[field] = value
            if field in removals:
                current = candidate[field]
                if current is None:
                    current = list(Equipment) if candidate["training_location"] == Location.FULL_GYM else []
                candidate[field] = [i for i in current if i not in removals[field]]
        if group[0] == "preferred_exercises":
            for field, opposite in (group, group[::-1]):
                # Uma exclusão explícita prevalece se a mensagem se contradisser.
                requested = set(updates.get(field, []))
                if field == "preferred_exercises":
                    requested -= set(updates.get(opposite, []))
                candidate[opposite] = [i for i in candidate[opposite] if i not in requested]
        try:
            data = UserProfile.model_validate(candidate).model_dump()
        except ValidationError:
            problems.extend(sorted(touched))
    return UserProfile.model_validate(data), problems
