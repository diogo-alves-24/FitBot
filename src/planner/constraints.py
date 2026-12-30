"""Restrições obrigatórias. Nenhuma pontuação as pode compensar."""
from src.models.exercise import Exercise
from src.models.user_profile import UserProfile


def violations(exercise: Exercise, profile: UserProfile) -> list[str]:
    """Motivos pelos quais o exercício é inelegível para este perfil ([] = elegível)."""
    reasons = []
    if exercise.id in profile.excluded_exercises:
        reasons.append("excluded_by_user")
    if profile.training_location not in exercise.compatible_locations:
        reasons.append("incompatible_location")
    if not exercise.is_performable_with(profile.effective_equipment()):
        reasons.append("missing_equipment")
    if exercise.difficulty.rank > profile.experience_level.rank:
        reasons.append("too_difficult")
    return reasons


def trains_recovering_muscle(exercise: Exercise, busy: set, rules: dict) -> bool:
    """`busy` contém os músculos principais treinados em dias adjacentes."""
    muscle = exercise.primary_muscle.value
    return muscle not in rules["recovery_exempt_muscles"] and muscle in busy
