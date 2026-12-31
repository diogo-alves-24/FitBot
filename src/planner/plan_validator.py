"""Validação independente do gerador. Erros invalidam o plano; avisos não."""
from collections import Counter
from dataclasses import dataclass, field

from src.models.user_profile import UserProfile
from src.models.workout import WorkoutPlan
from src.planner.constraints import violations
from src.planner.split_selector import adjacent
from src.planner.volume_manager import session_seconds, wants_cardio


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    direct_sets: Counter = field(default_factory=Counter)
    weighted_sets: Counter = field(default_factory=Counter)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def _matches(exercise, slot):
    return (exercise.movement_pattern in slot["patterns"]
            and (not slot["muscles"] or exercise.primary_muscle in slot["muscles"]))


def _required_slots(session, exercises, eligible, rules, report):
    """Um exercício só pode preencher uma posição, mesmo se os padrões se sobrepõem."""
    required = [slot for slot in rules["session_templates"].get(session.focus, [])
                if slot["required"]]
    matches = []
    for slot in required:
        label = f"{session.day}: {'/'.join(slot['patterns'])}"
        if not any(_matches(e, slot) for e in eligible):
            report.warnings.append("unavailable_movement: " + label)
            continue
        candidates = [e.id for e in exercises if _matches(e, slot)]
        if not candidates:
            report.errors.append("required_movement: " + label)
        else:
            matches.append(candidates)

    def assign(index, used):
        return index == len(matches) or any(
            assign(index + 1, used | {eid}) for eid in matches[index] if eid not in used)

    if not assign(0, set()):
        report.errors.append(f"required_movement_overlap: {session.day}")


def validate_plan(plan: WorkoutPlan, profile: UserProfile, by_id: dict,
                  rules: dict) -> ValidationReport:
    report = ValidationReport()
    errors, warnings = report.errors, report.warnings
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
    indirect = {}
    eligible = [e for e in by_id.values() if not violations(e, profile)]
    weight = rules["secondary_set_weight"]
    for session in plan.sessions:
        unknown = [p.exercise_id for p in session.exercises if p.exercise_id not in by_id]
        if unknown:
            errors.append(f"unknown_exercise: {unknown}")
            continue
        ids = [p.exercise_id for p in session.exercises]
        if wants_cardio(profile, by_id):
            blocks = [p for p in session.exercises if by_id[p.exercise_id].exercise_type == "cardio"]
            if len(blocks) != 1 or blocks[0] is not session.exercises[-1]:
                errors.append(f"cardio_required: {session.day}")
        if profile.cardio_minutes:
            cardio = [p for p in session.exercises if by_id[p.exercise_id].exercise_type == "cardio"]
            if (len(cardio) != 1 or cardio[0] is not session.exercises[-1]
                    or cardio[0].exercise_id not in rules["continuous_cardio"]
                    or cardio[0].sets != 1 or cardio[0].duration_seconds != profile.cardio_minutes * 60):
                errors.append(f"cardio_duration: {session.day}")
        _required_slots(session, [by_id[i] for i in ids], eligible, rules, report)
        if len(set(ids)) != len(ids):
            errors.append(f"duplicate_exercise: {session.day}")
        if not (rules["min_exercises_per_session"] <= len(ids)
                <= rules["max_exercises_per_session"] + int(session.extra_slot)):
            errors.append(f"exercise_count: {session.day}")
        if session.warmup_seconds != rules["warmup_seconds"]:
            errors.append(f"warmup_mismatch: {session.day}")
        seconds = session_seconds(session.exercises, by_id, rules)
        session_limit = session.time_limit(profile) * 60
        if seconds > session_limit:
            errors.append(f"duration_exceeded: {session.day}")
        if seconds != session.estimated_duration_seconds:
            errors.append(f"duration_mismatch: {session.day}")
        if seconds < 0.7 * session_limit:
            warnings.append(f"session_much_shorter_than_available: {session.day}")
        muscles = set()
        indirect[session.day] = set()
        for planned in session.exercises:
            exercise = by_id[planned.exercise_id]
            used.add(exercise.id)
            patterns.add(exercise.movement_pattern.value)
            errors += [f"{reason}: {exercise.id}" for reason in violations(exercise, profile)]
            if exercise.exercise_type != "cardio":
                volume[exercise.primary_muscle.value] += planned.sets
                for muscle in exercise.secondary_muscles:
                    report.weighted_sets[muscle.value] += weight * planned.sets
                    indirect[session.day].add(muscle.value)
                muscles.add(exercise.primary_muscle.value)
        frequency.update(muscles)
        trained[session.day] = muscles - set(rules["recovery_exempt_muscles"])

    maximum = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
    report.direct_sets.update(volume)
    report.weighted_sets.update(volume)
    warnings += [f"indirect_volume: {m}" for m, n in report.weighted_sets.items()
                 if volume[m] <= maximum < n]
    errors += [f"weekly_volume_exceeded: {m}" for m, n in volume.items() if n > maximum]
    for i, a in enumerate(trained):
        for b in list(trained)[i + 1:]:
            if a and b and adjacent(a, b) and trained[a] & trained[b]:
                errors.append(f"insufficient_recovery: {a}/{b}: {sorted(trained[a] & trained[b])}")
            if a and b and adjacent(a, b):
                overlap = (trained[a] & indirect[b]) | (trained[b] & indirect[a])
                if overlap:
                    warnings.append(f"indirect_recovery: {a}/{b}: {','.join(sorted(overlap))}")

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
    warnings += [f"priority_missing: {m}" for m in profile.priority_muscle_groups
                 if not frequency[m]]
    return report
