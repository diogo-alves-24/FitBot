import json

import pytest

from src.dialogue.dialogue_manager import DialogueManager
from src.llm.evaluate import evaluate, evaluate_dialogues
from src.llm.mock_provider import MockProvider
from src.llm.structured_output import extract
from src.models.conversation import ConversationState, EDITABLE_SLOTS, NLUResult, SlotUpdates

FULL = "Quero um plano de força, iniciante, 3 dias, 45 minutos, no ginásio"


@pytest.fixture
def chat(generator):
    state = ConversationState()
    bot = DialogueManager(MockProvider(), generator)
    return state, lambda message: bot.handle(state, message)


def test_schema():
    mock = MockProvider(['{"intents":["greet"]}'])
    extract(mock, [], "{}")
    schema = mock.calls[0][2]
    assert set(SlotUpdates.model_fields) == EDITABLE_SLOTS
    assert schema["$defs"]["SlotUpdates"]["additionalProperties"] is False
    assert "training_location" in schema["$defs"]["SlotUpdates"]["properties"]


@pytest.mark.parametrize("changes", [
    {"slot_updates": {"current_plan_id": None}},
    {"list_removals": {"name": ["Ana"]}},
    {"list_removals": {"available_days": ["never"]}},
    {"slot_removals": ["available_days"], "list_removals": {"available_days": ["monday"]}},
])
def test_bad_changes(changes):
    with pytest.raises(ValueError):
        NLUResult(intents=["provide_information"], **changes)


def test_pending_correction_cancel(chat):
    state, send = chat
    send(FULL)
    previous = state.profile.model_copy(deep=True)
    send("60 minutos")
    send("Treino em casa")
    assert not state.awaiting_confirmation
    send("Tenho halteres")
    assert state.awaiting_confirmation == "replace"
    send("Cancelar")
    assert state.profile == previous and not state.pending_slot
    assert state.previous_profile is None


def test_safety_rollback(chat):
    state, send = chat
    send(FULL)
    original = state.plan
    send("90 minutos")
    send("Tenho uma lesão")
    send("Sim")
    send("Treino no exterior")
    assert state.profile.session_duration_minutes == 45 and state.plan == original
    assert not state.awaiting_confirmation and not state.previous_profile


def test_ambiguous_change_preserves_plan(chat):
    state, send = chat
    send(FULL)
    original = state.plan
    send("60 ou 90 minutos?")
    send("O que significa série?")
    assert state.profile.session_duration_minutes == 45 and state.choices == [60, 90]
    send("A segunda opção")
    assert state.profile.session_duration_minutes == 90
    assert state.plan == original and state.awaiting_confirmation == "replace"
    send("Não")
    assert state.profile.session_duration_minutes == 45 and not state.choices


def test_day_and_exercise_references(chat):
    state, send = chat
    send(FULL)
    previous = state.profile
    send("Mostra um dia")
    assert send("sexta").startswith("Sexta-feira")
    assert send("E segunda?").startswith("Segunda-feira")
    send("Explica o exercício")
    explanation = send("supino")
    assert send("Explica esse exercício") == explanation
    assert state.profile == previous and state.awaiting_confirmation is None


def test_confirm_from_llm_cannot_delete(chat):
    state, send = chat
    send(FULL)
    send("Apaga o plano")
    bot = DialogueManager(MockProvider(['{"intents":["confirm"]}']))
    bot.handle(state, "espera")
    assert state.plan and state.awaiting_confirmation is None
    bot.handle(state, "sim")
    assert state.plan


def test_invalid_pair_preserves_profile(chat):
    state, send = chat
    send("Segunda e sexta")
    previous = state.profile
    send("Quarta e quinta, 12 dias")
    assert state.profile == previous


def test_pending_rule_does_not_override_model(chat):
    state, send = chat
    send("Quero um plano de força, iniciante, 3 dias")
    mock = MockProvider([json.dumps(dict(intents=["provide_information"],
                                        slot_updates=dict(session_duration_minutes=90)))])
    DialogueManager(mock).handle(state, "60 minutos mais meia hora")
    assert state.profile.session_duration_minutes == 90


def test_evaluation():
    report = evaluate(MockProvider(), [{"text": "Olá", "intent": "greet", "slots": {}}])
    assert report["intent_accuracy"] == report["fallback_rate"] == 1
    assert report["slot_f1"] is None
    assert evaluate_dialogues(MockProvider())["task_success"] == 1


def test_metrics_separate_model_from_fallback():
    mock = MockProvider(["erro", '{"intents":["goodbye"]}'])
    report = evaluate(mock, [{"text": "Olá", "intent": "greet"},
                             {"text": "Adeus", "intent": "goodbye"}])
    assert report["json_validity"] == 0.5
    assert report["fallback_rate"] == 0.5
    assert report["model_only"]["cases"] == 1
    assert report["model_only"]["intent_accuracy"] == 0
    assert report["intent_accuracy"] == 0.5
