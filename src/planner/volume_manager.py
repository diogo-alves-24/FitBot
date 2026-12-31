"""Prescrição (séries, repetições, descanso) e estimativa da duração, em segundos."""
from src.models.exercise import Exercise, ExerciseType, Laterality, Level
from src.models.user_profile import UserProfile
from src.models.workout import PlannedExercise


def wants_cardio(profile, catalog):
    return bool(profile.cardio_minutes or "cardio" in profile.training_preferences
                or any(i in catalog and catalog[i].exercise_type == "cardio"
                       for i in profile.preferred_exercises))


def prescribe(exercise: Exercise, profile: UserProfile, rules: dict,
              sets: int | None = None, short_rest: bool = False) -> PlannedExercise:
    goal = rules["goals"][profile.training_goal.value]
    level = profile.experience_level
    base = goal[exercise.mechanics.value]
    rest = base["rest_min" if short_rest else "rest"]
    sets = sets or rules["sets"][level.value]

    if exercise.exercise_type == ExerciseType.CARDIO:
        if exercise.id in rules["continuous_cardio"]:
            seconds = profile.cardio_minutes * 60 if profile.cardio_minutes else (goal["cardio_seconds"] or 300)
            return PlannedExercise(exercise_id=exercise.id, sets=1, duration_seconds=seconds,
                                   rest_seconds=0)
        interval = rules["interval_cardio"]
        return PlannedExercise(exercise_id=exercise.id, sets=interval["sets"],
                               duration_seconds=interval["work_seconds"],
                               rest_seconds=interval["rest_seconds"])
    if exercise.is_timed:
        return PlannedExercise(exercise_id=exercise.id, sets=sets,
                               duration_seconds=rules["hold_seconds"][level.value],
                               rest_seconds=rest)

    reps = base["reps"]
    if profile.training_goal.value == "strength" and exercise.mechanics.value == "compound":
        # Sem carga externa relevante não faz sentido prescrever séries muito curtas.
        unloaded = any({e.value for e in option} <= {"resistance_bands", "bench", "pull_up_bar",
                                                     "dip_bars"}
                       for option in exercise.equipment_options)
        if unloaded:
            reps = goal["unloaded_reps"]
        elif level == Level.BEGINNER:
            reps = goal["beginner_compound_reps"]
    return PlannedExercise(exercise_id=exercise.id, sets=sets, reps_min=reps[0],
                           reps_max=reps[1], rest_seconds=rest)


def exercise_seconds(planned: PlannedExercise, exercise: Exercise) -> int:
    """Estimativa prudente (usa o máximo de repetições). Sem descanso após a última série."""
    work = planned.duration_seconds or planned.reps_max * exercise.seconds_per_rep
    if exercise.laterality == Laterality.UNILATERAL and exercise.exercise_type != ExerciseType.CARDIO:
        work *= 2
    return round(exercise.setup_seconds + planned.sets * work
                 + (planned.sets - 1) * planned.rest_seconds)


def session_seconds(planned: list[PlannedExercise], by_id: dict, rules: dict) -> int:
    if not planned:
        return 0
    return (rules["warmup_seconds"] + rules["transition_seconds"] * (len(planned) - 1)
            + sum(exercise_seconds(p, by_id[p.exercise_id]) for p in planned))
