import itertools

import pytest

from src.models.user_profile import TrainingGoal
from src.planner.plan_generator import IncompleteProfileError, InfeasiblePlanError
from src.planner.plan_validator import validate_plan

SCENARIOS = {
    "iniciante_em_casa_sem_equipamento": dict(experience_level="beginner",
                                              training_location="home_no_equipment"),
    "intermedio_4_dias_ginasio": dict(sessions_per_week=4),
    "apenas_halteres": dict(training_location="home_equipment", available_equipment=["dumbbells"]),
    "varias_exclusoes": dict(excluded_exercises=["barbell_back_squat", "barbell_bench_press",
                                                 "barbell_deadlift", "leg_press"]),
    "duracao_limitada": dict(session_duration_minutes=25),
}


def planned_ids(result):
    return [p.exercise_id for s in result.plan.sessions for p in s.exercises]


def assert_hard_constraints(generator, profile, result):
    assert result.report.errors == []
    assert len(result.plan.sessions) == profile.effective_sessions
    for session in result.plan.sessions:
        assert session.estimated_duration_seconds <= profile.session_duration_minutes * 60
    for exercise_id in planned_ids(result):
        exercise = generator.by_id[exercise_id]
        assert exercise_id not in profile.excluded_exercises
        assert exercise.is_performable_with(profile.effective_equipment())
        assert exercise.difficulty.rank <= profile.experience_level.rank
        assert profile.training_location in exercise.compatible_locations


@pytest.mark.parametrize("changes", SCENARIOS.values(), ids=SCENARIOS.keys())
def test_scenarios(generator, make_profile, changes):
    profile = make_profile(**changes)
    assert_hard_constraints(generator, profile, generator.generate(profile))


@pytest.mark.parametrize("goal, sessions", list(itertools.product(TrainingGoal, range(1, 7))))
def test_every_goal_and_frequency(generator, make_profile, goal, sessions):
    profile = make_profile(training_goal=goal, sessions_per_week=sessions)
    assert_hard_constraints(generator, profile, generator.generate(profile))


def test_determinism_and_language_independence(generator, make_profile):
    first = generator.generate(make_profile(preferred_language="pt-PT"), seed=7)
    second = generator.generate(make_profile(preferred_language="en"), seed=7)
    assert first.plan.sessions == second.plan.sessions


def test_uses_requested_days(generator, make_profile):
    days = ["tuesday", "thursday", "saturday"]
    result = generator.generate(make_profile(available_days=days))
    assert [s.day.value for s in result.plan.sessions] == days


def test_preferred_split_and_exercise(generator, make_profile):
    result = generator.generate(make_profile(preferred_split="push_pull_legs",
                                             preferred_exercises=["barbell_bench_press"]))
    assert result.plan.split == "push_pull_legs"
    assert "barbell_bench_press" in planned_ids(result)


def test_missing_pull_is_reported(generator, make_profile):
    result = generator.generate(make_profile(experience_level="beginner",
                                             training_location="home_no_equipment"))
    assert "missing_pattern: horizontal_pull" in result.report.warnings


def test_incomplete_profile(generator, make_profile):
    with pytest.raises(IncompleteProfileError):
        generator.generate(make_profile(training_goal=None))


@pytest.mark.parametrize("changes", [
    dict(excluded_exercises="ALL"),
    dict(session_duration_minutes=15, training_goal="strength", excluded_exercises="LONG"),
])
def test_impossible_constraints_are_proven(generator, make_profile, changes):
    if changes.get("excluded_exercises") == "ALL":
        changes = dict(excluded_exercises=list(generator.by_id))
    elif changes.get("excluded_exercises") == "LONG":
        keep = {"barbell_back_squat", "barbell_bench_press", "barbell_deadlift"}
        changes = changes | {"excluded_exercises": [i for i in generator.by_id if i not in keep]}
    with pytest.raises(InfeasiblePlanError) as error:
        generator.generate(make_profile(**changes))
    assert error.value.proven


def test_unknown_exclusion_is_not_silently_ignored(generator, make_profile):
    with pytest.raises(ValueError, match="desconhecidos"):
        generator.generate(make_profile(excluded_exercises=["agachamentoo"]))


def test_validator_catches_tampering(generator, make_profile):
    profile = make_profile()
    plan = generator.generate(profile).plan.model_copy(deep=True)
    plan.sessions[0].exercises.append(plan.sessions[0].exercises[0])
    plan.sessions[1].exercises[0].exercise_id = "nao_existe"
    excluded = plan.sessions[2].exercises[0].exercise_id
    strict = make_profile(excluded_exercises=[excluded])
    errors = " ".join(validate_plan(plan, strict, generator.by_id, generator.rules).errors)
    for code in ("duplicate_exercise", "unknown_exercise", "excluded_by_user", "duration_mismatch"):
        assert code in errors


def test_week_marks_rest_days(generator, make_profile):
    days = ["monday", "wednesday", "friday"]
    week = generator.generate(make_profile(available_days=days)).plan.week()
    assert len(week) == 7
    assert [d.value for d, session in week if session] == days
    assert [d.value for d, session in week if session is None] == [
        "tuesday", "thursday", "saturday", "sunday"]
