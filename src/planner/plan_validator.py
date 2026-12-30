"""Validação independente do gerador. Erros invalidam o plano; avisos não."""
from collections import Counter
from dataclasses import dataclass, field

from src.models.user_profile import UserProfile
from src.models.workout import WorkoutPlan
from src.planner.constraints import violations
from src.planner.split_selector import adjacent
from src.planner.volume_manager import session_seconds


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def validate_plan(plan: WorkoutPlan, profile: UserProfile, by_id: dict,
                  rules: dict) -> ValidationReport:
    report = ValidationReport()
    errors, warnings = report.errors, report.warnings
    limit = profile.session_duration_minutes * 60
    if len(plan.sessions) != profile.effective_sessions:
        errors.append("session_count")
    days = [s.day for s in plan.sessions]
    if None in days or len(set(days)) != len(days):
        errors.append("invalid_days")
    if profile.available_days and not set(days) <= set(profile.available_days):
        errors.append("day_not_available")
    templates = [c["sessions"] for c in rules["splits"].get(str(len(plan.sessions)), [])
                 if c["split"] == plan.split]
    if [s.focus for s in plan.sessions] not in templates:
        errors.append("split_incoherent")

    volume, frequency, trained, patterns, used = Counter(), Counter(), {}, set(), set()
    for session in plan.sessions:
        unknown = [p.exercise_id for p in session.exercises if p.exercise_id not in by_id]
        if unknown:
            errors.append(f"unknown_exercise: {unknown}")
            continue
        ids = [p.exercise_id for p in session.exercises]
        if len(set(ids)) != len(ids):
            errors.append(f"duplicate_exercise: {session.day}")
        if not (rules["min_exercises_per_session"] <= len(ids)
                <= rules["max_exercises_per_session"]):
            errors.append(f"exercise_count: {session.day}")
        seconds = session_seconds(session.exercises, by_id, rules)
        if seconds > limit:
            errors.append(f"duration_exceeded: {session.day}")
        if seconds != session.estimated_duration_seconds:
            errors.append(f"duration_mismatch: {session.day}")
        if seconds < 0.7 * limit:
            warnings.append(f"session_much_shorter_than_available: {session.day}")
        muscles = set()
        for planned in session.exercises:
            exercise = by_id[planned.exercise_id]
            used.add(exercise.id)
            patterns.add(exercise.movement_pattern.value)
            errors += [f"{reason}: {exercise.id}" for reason in violations(exercise, profile)]
            if exercise.exercise_type != "cardio":
                volume[exercise.primary_muscle.value] += planned.sets
                muscles.add(exercise.primary_muscle.value)
        frequency.update(muscles)
        trained[session.day] = muscles - set(rules["recovery_exempt_muscles"])

    maximum = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
    errors += [f"weekly_volume_exceeded: {m}" for m, n in volume.items() if n > maximum]
    for i, a in enumerate(trained):
        for b in list(trained)[i + 1:]:
            if a and b and adjacent(a, b) and trained[a] & trained[b]:
                errors.append(f"insufficient_recovery: {a}/{b}: {sorted(trained[a] & trained[b])}")

    for label, options in {"horizontal_push": {"horizontal_push"},
                           "horizontal_pull": {"horizontal_pull"},
                           "vertical_pull": {"vertical_pull"},
                           "knee_dominant": {"squat", "lunge"},
                           "hip_hinge": {"hip_hinge"}, "core": {"core"}}.items():
        if not patterns & options:
            warnings.append(f"missing_pattern: {label}")
    for muscle in rules["major_muscles"]:
        if frequency[muscle] == 0:
            warnings.append(f"muscle_without_direct_work: {muscle}")
    if len(plan.sessions) >= 2:
        low = sorted(m for m, n in frequency.items() if n < 2)
        if low:
            warnings.append(f"trained_directly_once_a_week: {low}")
    warnings += [f"preference_not_met: {i}" for i in profile.preferred_exercises if i not in used]
    return report
