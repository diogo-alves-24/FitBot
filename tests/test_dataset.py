import copy
import json

import pytest

from src.models.exercise import Equipment, Location, MovementPattern, MuscleGroup
from src.services.exercise_service import (DEFAULT_DATASET, DatasetError, coverage_report,
                                           load_exercises, parse_dataset)


@pytest.fixture(scope="module")
def exercises():
    return load_exercises()


@pytest.fixture
def records():
    return copy.deepcopy(json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))[:5])


def closed(records):
    for r in records:
        r["alternatives"] = []
    return records


def test_dataset_size_and_coverage(exercises):
    assert len(exercises) >= 177
    assert {e.movement_pattern for e in exercises} == set(MovementPattern)
    assert {e.primary_muscle for e in exercises} == set(MuscleGroup)
    used = {eq for e in exercises for option in e.equipment_options for eq in option}
    assert used == set(Equipment)


@pytest.mark.parametrize("term,exercise_id", [
    ("cadeira extensora", "leg_extension"), ("cadeira flexora", "lying_leg_curl"),
    ("RDL", "barbell_romanian_deadlift"), ("barra fixa", "pull_up"),
    ("prensa", "leg_press"), ("rosca concentrada", "concentration_curl"),
])
def test_gym_aliases(exercises, term, exercise_id):
    from src.dialogue.slot_manager import resolve_exercise
    exact, _ = resolve_exercise(term, exercises)
    assert exercise_id in exact


def test_bodyweight_location_is_consistent(exercises):
    for e in exercises:
        if Location.HOME_NO_EQUIPMENT in e.compatible_locations:
            assert e.is_performable_with(set()), e.id


def test_equipment_alternatives_are_or_of_ands(exercises):
    by_id = {e.id: e for e in exercises}
    assert by_id["goblet_squat"].is_performable_with({Equipment.KETTLEBELL})
    assert not by_id["dumbbell_bench_press"].is_performable_with({Equipment.DUMBBELLS})


def test_known_gap_no_pulling_without_equipment(exercises):
    """Lacuna conhecida: o planeador (Fase 2) tem de a tratar explicitamente."""
    patterns = coverage_report(exercises)["home_no_equipment"]
    assert "horizontal_pull" not in patterns and "vertical_pull" not in patterns


@pytest.mark.parametrize("mutate, message", [
    (lambda r: r.append(copy.deepcopy(r[0])), "id duplicado"),
    (lambda r: r[0].update(alternatives=["nao_existe"]), "referência inválida"),
    (lambda r: r[0].update(alternatives=[r[0]["id"]]), "referência inválida"),
    (lambda r: r[0].pop("primary_muscle"), "primary_muscle"),
    (lambda r: r[1]["aliases"].append(r[0]["name"]["pt_PT"].upper()), "nome ambíguo"),
    (lambda r: r[0].update(equipment_options=[["laser"]]), "equipment_options"),
    (lambda r: r[0].update(review_status="reviewed"), "fonte"),
])
def test_invalid_datasets_are_rejected(records, mutate, message):
    records = closed(records)
    mutate(records)
    with pytest.raises(DatasetError, match=message):
        parse_dataset(records)
