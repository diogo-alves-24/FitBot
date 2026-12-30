from src.planner.constraints import violations


def test_each_violation_is_reported(generator, make_profile):
    profile = make_profile(experience_level="beginner", training_location="home_no_equipment",
                           excluded_exercises=["barbell_front_squat"])
    assert violations(generator.by_id["barbell_front_squat"], profile) == [
        "excluded_by_user", "incompatible_location", "missing_equipment", "too_difficult"]
    assert violations(generator.by_id["push_up"], profile) == []
