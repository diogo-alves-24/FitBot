import pytest

from src.models.exercise import Laterality
from src.planner import scoring
from src.planner.rules import load_weights, validate_weights
from src.planner.volume_manager import exercise_seconds, prescribe, session_seconds


def test_score_in_range_and_equals_weighted_sum(generator, make_profile):
    for exercise in generator.exercises:
        result = scoring.score(exercise, make_profile(), scoring.WeekState(), generator.rules,
                               generator.weights, 300, 200)
        assert 0 <= result.total <= 1
        assert result.total == pytest.approx(
            sum(generator.weights[k] * v for k, v in result.components.items()))


def test_week_state_changes_scores(generator, make_profile):
    exercise, profile, state = generator.by_id["push_up"], make_profile(), scoring.WeekState()
    variety = scoring.exercise_variety(exercise, state)
    coverage = scoring.muscle_coverage(exercise, profile, state, generator.rules)
    state.uses["push_up"] += 1
    state.sets_per_muscle["chest"] += 6
    assert scoring.exercise_variety(exercise, state) < variety
    assert scoring.muscle_coverage(exercise, profile, state, generator.rules) < coverage


def test_preference_bonus(generator, make_profile):
    exercise = generator.by_id["push_up"]
    assert scoring.user_preferences(exercise, make_profile(preferred_exercises=["push_up"])) == 1
    assert scoring.user_preferences(exercise, make_profile()) < 0.5


@pytest.mark.parametrize("change", [{"goal_compatibility": 0.5}, {"extra": 0.0}])
def test_invalid_weights(change):
    with pytest.raises(ValueError):
        validate_weights(load_weights() | change)


def test_duration_formula_has_no_rest_after_last_set(generator, make_profile):
    exercise = generator.by_id["push_up"]  # 3 s/rep, 10 s de preparação
    planned = prescribe(exercise, make_profile(), generator.rules)  # 3 x 12, 120 s
    assert exercise.laterality == Laterality.BILATERAL
    assert exercise_seconds(planned, exercise) == 10 + 3 * 36 + 2 * 120
    assert session_seconds([planned, planned], generator.by_id, generator.rules) == \
        300 + 45 + 2 * 358
