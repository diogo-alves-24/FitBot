"""Componentes da pontuação (restrições suaves), todos entre 0 e 1."""
from collections import Counter
from dataclasses import dataclass, field

from src.models.exercise import Equipment, Exercise
from src.models.user_profile import UserProfile
from src.models.workout import ScoreBreakdown


@dataclass
class WeekState:
    """Plano parcialmente construído: faz mudar as pontuações seguintes."""
    sets_per_muscle: Counter = field(default_factory=Counter)
    uses: Counter = field(default_factory=Counter)


def goal_compatibility(exercise, profile, rules) -> float:
    config = rules["goals"][profile.training_goal.value]
    kind = exercise.exercise_type.value
    value = config["affinity"][exercise.mechanics.value if kind == "strength" else kind]
    # Sem carga externa é mais difícil progredir em força e hipertrofia (heurística).
    loaded = equipment_preference(exercise, profile) == 1.0
    return value if loaded else value * config.get("unloaded_factor", 1.0)


def muscle_coverage(exercise, profile, state: WeekState, rules) -> float:
    """Favorece músculos ainda pouco trabalhados e os prioritários."""
    limit = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]

    def deficit(muscle):
        return max(0.0, 1 - state.sets_per_muscle[muscle] / limit)

    score = deficit(exercise.primary_muscle)
    if exercise.secondary_muscles:
        secondary = sum(map(deficit, exercise.secondary_muscles)) / len(exercise.secondary_muscles)
        score = 0.7 * score + 0.3 * secondary
    priorities = profile.priority_muscle_groups
    if priorities and exercise.primary_muscle not in priorities:
        score *= 0.7
    return score


def experience_compatibility(exercise, profile) -> float:
    """Exercícios mais fáceis são só ligeiramente penalizados."""
    gap = profile.experience_level.rank - exercise.difficulty.rank
    return 0.0 if gap < 0 else 1 - 0.15 * gap


def user_preferences(exercise, profile) -> float:
    if exercise.id in profile.preferred_exercises:
        return 1.0
    prefs = set(profile.training_preferences)
    if exercise.mechanics in prefs or (exercise.exercise_type != "cardio" and
            any(set(option) <= profile.effective_equipment() and (
                ("bodyweight" in prefs and not option)
                or ("machines" in prefs and any(eq.endswith("_machine") for eq in option))
                or ("free_weights" in prefs and set(option) & {"barbell", "dumbbells", "kettlebell"})
            ) for option in exercise.equipment_options)):
        return 0.9
    return 0.8 if exercise.primary_muscle in profile.priority_muscle_groups else 0.3


def exercise_variety(exercise, state: WeekState) -> float:
    return 1 / (1 + 2 * state.uses[exercise.id])


def time_efficiency(seconds: int, fastest: int) -> float:
    """Razão para o mais rápido: diferenças pequenas pesam pouco."""
    return fastest / seconds


def equipment_preference(exercise: Exercise, profile: UserProfile) -> float:
    """Heurística: carga externa disponível > bandas > peso corporal."""
    available = profile.effective_equipment()
    usable = [set(o) for o in exercise.equipment_options if set(o) <= available]
    if any(o - {Equipment.BENCH, Equipment.RESISTANCE_BANDS} for o in usable):
        return 1.0
    return 0.6 if any(Equipment.RESISTANCE_BANDS in o for o in usable) else 0.4


def score(exercise, profile, state, rules, weights, seconds, fastest) -> ScoreBreakdown:
    parts = {
        "goal_compatibility": goal_compatibility(exercise, profile, rules),
        "muscle_coverage": muscle_coverage(exercise, profile, state, rules),
        "experience_compatibility": experience_compatibility(exercise, profile),
        "user_preferences": user_preferences(exercise, profile),
        "exercise_variety": exercise_variety(exercise, state),
        "time_efficiency": time_efficiency(seconds, fastest),
        "equipment_preference": equipment_preference(exercise, profile),
    }
    total = round(sum(weights[name] * value for name, value in parts.items()), 9)
    return ScoreBreakdown(components=parts, total=min(1.0, total))
