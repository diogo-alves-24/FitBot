import json

import pytest

from src.dialogue.fallback_nlu import interpret
from src.dialogue.hybrid_nlu import combine
from src.llm.evaluate import DIALOGUES, EXTRA, evaluate
from src.llm.mock_provider import MockProvider
from src.models.conversation import NLUResult
from src.utils.config import DATA_DIR


def prediction(intent="provide_information", **updates):
    return NLUResult(intents=[intent], slot_updates=updates)


@pytest.mark.parametrize("text,expected", [
    ("Segunda e sexta", ["monday", "friday"]),
    ("De segunda a sexta", ["monday", "tuesday", "wednesday", "thursday", "friday"]),
    ("De sexta até segunda", ["friday", "saturday", "sunday", "monday"]),
    ("À quinta-feira e à terça", ["thursday", "tuesday"]),
])
def test_weekday_correction(text, expected):
    got = combine(text, prediction(available_days=["saturday"]))
    assert got.slot_updates.available_days == expected


def test_query_does_not_change_days():
    got = combine("Qual é o treino de segunda?", prediction(available_days=["friday"]))
    assert got.target_day == "monday" and got.intents == ["show_day"]
    assert not got.slot_updates.changes()


def test_no_hallucinated_days():
    got = combine("Consigo treinar 5 dias", prediction(available_days=["monday"]))
    assert got.slot_updates.changes() == {"sessions_per_week": 5}


def test_negative_clause():
    got = combine("Tenho halteres mas não tenho banco",
                  prediction(available_equipment=["dumbbells", "bench"]))
    assert got.slot_updates.available_equipment == ["dumbbells"]
    assert got.list_removals == {"available_equipment": ["bench"]}


def test_undo_exclusion():
    got = combine("Já não quero excluir o supino.", prediction("exclude_exercise"))
    assert got.intents == ["include_exercise"]
    assert got.list_removals == {"excluded_exercises": ["supino"]}


def test_guards():
    assert not combine("O que é hipertrofia?", prediction(training_goal="hypertrophy")).slot_updates.changes()
    assert not combine("Não quero força", prediction()).slot_updates.changes()
    assert not interpret("A segunda opção").slot_updates.available_days
    assert combine("Não apagues o plano", prediction("reset_plan")).intents == ["deny"]


def test_ambiguous_time():
    got = combine("Entre 45 e 60 minutos", prediction(session_duration_minutes=45))
    assert got.requires_clarification and got.ambiguous_fields == ["session_duration_minutes"]
    assert got.slot_updates.session_duration_minutes is None


def test_split_and_scenarios():
    dev, val, test = [json.loads((DATA_DIR / file).read_text(encoding="utf-8"))
                 for file in ("evaluation.json", "evaluation_validation.json", "evaluation_test.json")]
    assert len({c["text"] for c in dev + val + test}) == len(dev) + len(val) + len(test)
    assert len(DIALOGUES + EXTRA) >= 20


def test_three_scores_and_trace():
    raw = '{"intents":["provide_information"],"slot_updates":{}}'
    trace = []
    report = evaluate(MockProvider([raw]), [
        dict(text="Uma hora", intent="provide_information", slots={"session_duration_minutes": 60})
    ], trace)
    assert report["model_only"]["slot_recall"] == 0
    assert report["rules_only"]["slot_f1"] == 1
    assert report["slot_f1"] == 0 and report["fallback_rate"] == 0
    assert trace[0]["source"] == "llm" and trace[0]["pipeline"]["slot_updates"] == {}
    assert trace[0]["responses"] == [raw]


@pytest.mark.parametrize("text,minutes", [
    ("Um quarto de hora", 15), ("Três quartos de hora", 45),
    ("1h30", 90), ("Duas horas e meia", 150), ("Uma hora e 15 minutos", 75)
])
def test_duration(text, minutes):
    assert interpret(text).slot_updates.session_duration_minutes == minutes


def test_equipment_is_not_invented():
    got = combine("Não tenho banco", prediction(available_equipment=["barbell"]))
    assert got.list_removals["available_equipment"] == ["bench"]
    assert got.slot_updates.available_equipment is None
    bar = combine("Tenho barra de elevações", prediction(available_equipment=["barbell"]))
    assert bar.slot_updates.available_equipment == ["pull_up_bar"]


def test_invalid_frequency_cannot_be_rounded_down():
    got = combine("Afinal 12 dias", prediction(sessions_per_week=1))
    assert got.slot_updates.sessions_per_week is None
    assert "sessions_per_week" in got.slot_updates._invalid
