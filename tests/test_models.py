import pytest
from pydantic import ValidationError

from src.models.conversation import NLUResult
from src.models.exercise import Equipment
from src.models.user_profile import UserProfile
from src.models.workout import PlannedExercise
from src.utils.config import load_settings


def test_empty_profile_lists_required_fields():
    assert UserProfile().missing_fields() == [
        "training_goal", "experience_level", "sessions_per_week",
        "session_duration_minutes", "training_location"]


def test_complete_profile_and_sessions_derived_from_days():
    profile = UserProfile(training_goal="hypertrophy", experience_level="intermediate",
                          available_days=["monday", "friday"], session_duration_minutes=60,
                          training_location="full_gym")
    assert profile.is_complete and profile.effective_sessions == 2
    assert profile.effective_equipment() == set(Equipment)


def test_home_with_equipment_requires_equipment():
    profile = UserProfile(training_location="home_equipment")
    assert "available_equipment" in profile.missing_fields()


@pytest.mark.parametrize("data", [
    {"sessions_per_week": 7},
    {"sessions_per_week": 3, "available_days": ["monday"]},
    {"preferred_exercises": ["push_up"], "excluded_exercises": ["push_up"]},
    {"training_location": "home_no_equipment", "available_equipment": ["barbell"]},
    {"campo_desconhecido": 1},
])
def test_invalid_profiles(data):
    with pytest.raises(ValidationError):
        UserProfile(**data)


@pytest.mark.parametrize("data", [
    {"slot_updates": {"user_id": "outro"}},
    {"slot_updates": {"xpto": 1}},
    {"slot_updates": {"training_goal": "strength"}, "slot_removals": ["training_goal"]},
])
def test_nlu_rejects_protected_unknown_or_contradictory_slots(data):
    with pytest.raises(ValidationError):
        NLUResult(intents=["provide_information"], **data)


def test_planned_exercise_needs_reps_or_duration():
    PlannedExercise(exercise_id="push_up", sets=3, reps_min=8, reps_max=12, rest_seconds=60)
    PlannedExercise(exercise_id="front_plank", sets=3, duration_seconds=30, rest_seconds=60)
    with pytest.raises(ValidationError):
        PlannedExercise(exercise_id="push_up", sets=3, rest_seconds=60)


def test_settings_from_environment_hide_secrets():
    settings = load_settings({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "segredo", "LLM_MODEL": ""})
    assert settings.llm_provider == "openai" and settings.llm_model is None
    assert "segredo" not in repr(settings)
