import pytest

from src.models.user_profile import UserProfile
from src.planner.plan_generator import PlanGenerator


@pytest.fixture(scope="session")
def generator():
    return PlanGenerator()


@pytest.fixture
def make_profile():
    def build(**changes):
        data = dict(training_goal="hypertrophy", experience_level="intermediate",
                    sessions_per_week=3, session_duration_minutes=60,
                    training_location="full_gym")
        return UserProfile(**(data | changes))
    return build
