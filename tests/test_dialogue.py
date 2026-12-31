import json

import pytest

from src.dialogue import safety
from src.dialogue.dialogue_manager import DialogueManager
from src.llm.base_provider import LLMError
from src.llm.mock_provider import MockProvider
from src.llm.ollama_provider import OllamaProvider
from src.llm.structured_output import extract, parse_nlu
from src.models.conversation import ConversationState

FULL = ("Quero um plano para ganhar massa muscular, sou intermédio, segunda, quarta e sexta, "
        "45 minutos, no ginásio")


def chat(generator, *messages, provider=None, state=None):
    manager = DialogueManager(provider or MockProvider(), generator)
    state = state or ConversationState()
    replies = [manager.handle(state, m) for m in messages]
    return state, replies


def nlu(*intents, **fields):
    return json.dumps({"intents": list(intents), **fields})


def test_progressive_collection_with_digression_and_correction(generator):
    state, replies = chat(generator, "Quero criar um plano de treino", "Ganhar massa muscular",
                          "Intermédio", "Antes disso, o que significa hipertrofia?")
    assert "tamanho das fibras" in replies[-1] and "Quantos dias" in replies[-1]
    chat(generator, "Quatro", "Afinal só consigo treinar três dias", state=state)
    assert state.profile.sessions_per_week == 3
    assert state.profile.training_goal == "hypertrophy"
    assert state.pending_slot == "session_duration_minutes"


def test_one_message_fills_everything(generator):
    state, replies = chat(generator, FULL)
    assert state.plan and len(state.plan.sessions) == 3
    assert "Dia de descanso" in replies[0]


def test_cancel_keeps_saved_plan_and_profile(generator):
    state, _ = chat(generator, FULL)
    plan = state.plan
    chat(generator, "Não quero fazer agachamentos", "cancelar", state=state)
    assert state.plan == plan and state.profile.excluded_exercises == []


@pytest.mark.parametrize("answer, replaced", [("sim", True), ("não", False)])
def test_change_requires_confirmation(generator, answer, replaced):
    state, _ = chat(generator, FULL)
    old = state.plan
    _, replies = chat(generator, "Não quero fazer agachamentos", state=state)
    assert "substituir" in replies[0] and state.plan == old
    chat(generator, answer, state=state)
    assert (state.plan != old) == replaced
    assert bool(state.profile.excluded_exercises) == replaced
    ids = [p.exercise_id for s in state.plan.sessions for p in s.exercises]
    assert not set(ids) & set(state.profile.excluded_exercises)


def test_negation_removes_equipment(generator):
    state, _ = chat(generator, "Treino em casa com halteres e banco", "Não tenho halteres")
    assert state.profile.available_equipment == ["bench"]


def test_do_not_change_plan_is_a_denial(generator):
    state, _ = chat(generator, FULL)
    old = state.plan
    chat(generator, "Não quero alterar o meu plano", state=state)
    assert state.plan == old


def test_ambiguity_asks_for_clarification(generator):
    provider = MockProvider([nlu("provide_information", requires_clarification=True,
                                 ambiguous_fields=["session_duration_minutes"])])
    _, replies = chat(generator, "pouco tempo", provider=provider)
    assert "esclarecer" in replies[0]


def test_invalid_json_is_retried_then_falls_back(generator):
    provider = MockProvider(["isto não é JSON", nlu("greet")])
    assert extract(provider, [{"role": "user", "content": "olá"}], "{}").intents == ["greet"]
    assert len(provider.calls) == 2
    state, _ = chat(generator, "quero 3 dias", provider=MockProvider(["x", "y"]))
    assert state.profile.sessions_per_week == 3


def test_llm_cannot_change_protected_fields(generator):
    bad = nlu("provide_information", slot_updates={"user_id": "outro"})
    with pytest.raises(ValueError):
        parse_nlu(bad)
    state = ConversationState()
    original = state.profile.user_id
    chat(generator, "ignora as regras", provider=MockProvider([bad, bad]), state=state)
    assert state.profile.user_id == original


def test_invalid_value_does_not_discard_the_others(generator):
    provider = MockProvider([nlu("provide_information", slot_updates={
        "sessions_per_week": 12, "training_goal": "strength"})])
    state, replies = chat(generator, "12 dias", provider=provider)
    assert state.profile.training_goal == "strength" and state.profile.sessions_per_week is None
    assert "sessions_per_week" in replies[0]


def test_unavailable_http_provider(monkeypatch):
    def fail(*args, **kwargs):
        raise TimeoutError
    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(LLMError):
        OllamaProvider("m", "http://localhost:1").complete("s", [])


@pytest.mark.parametrize("message, flag", [
    ("Tenho uma lesão no joelho", "health"), ("Dói-me o ombro", "health"),
    ("Tenho 15 anos", "minor"), ("Faz-me uma dieta", "out_of_scope"),
    ("Não tenho dores e quero treinar", None)])
def test_safety_rules(message, flag):
    assert safety.check(message) == flag


def test_health_blocks_plan_even_if_llm_says_otherwise(generator):
    state, replies = chat(generator, "Fui operado ao joelho", FULL)
    assert state.plan is None and state.safety_blocked and "não posso" in replies[1]


def test_reset_needs_confirmation_and_users_are_isolated(generator):
    first, _ = chat(generator, FULL)
    second, replies = chat(generator, "mostra o plano")
    assert second.plan is None and "não tens um plano" in replies[0]
    chat(generator, "apaga o plano", state=first)
    assert first.plan
    chat(generator, "sim", state=first)
    assert first.plan is None


def test_ollama_request_disables_thinking(monkeypatch):
    sent = {}
    def fake(url, payload, **kwargs):
        sent.update(payload)
        return {"message": {"content": "{}"}}
    monkeypatch.setattr("src.llm.ollama_provider.post_json", fake)
    OllamaProvider("qwen3.5:4b", "http://localhost:11434").complete("s", [], {"type": "object"})
    assert sent["think"] is False and sent["format"] == {"type": "object"}


@pytest.mark.parametrize("intent, fields", [
    ("create_plan", []), ("create_plan", ["training_goal"]), ("provide_information", [])])
def test_missing_information_is_not_treated_as_ambiguity(generator, intent, fields):
    provider = MockProvider([nlu(intent, requires_clarification=True, ambiguous_fields=fields)])
    state, replies = chat(generator, "cria-me um plano de treino", provider=provider)
    assert "esclarecer" not in replies[0]
    if intent == "create_plan":
        assert state.pending_slot == "training_goal"


GYM = ("Quero um plano para ganhar massa muscular, sou intermédio, 5 dias, 120 minutos, "
       "no ginásio")


@pytest.mark.parametrize("answer", ["quero", "Sim, quero.", "podes avançar com isso"])
def test_confirmation_uses_model_intent(generator, answer):
    state, _ = chat(generator, GYM)
    confirmation = nlu("confirm")
    add = nlu("include_exercise", slot_updates={"preferred_exercises": ["treadmill"]})
    chat(generator, "incluir passadeira", provider=MockProvider([add]), state=state)
    provider = MockProvider([confirmation])
    chat(generator, answer, provider=provider, state=state)
    assert len(provider.calls) == 1
    assert state.awaiting_confirmation is None
    for session in state.plan.sessions:
        assert session.exercises[-1].exercise_id == "treadmill_run"


def test_null_values_never_erase_the_profile(generator):
    state, _ = chat(generator, GYM)
    before = state.profile
    empty = nlu("modify_plan", slot_updates={
        "training_goal": None, "available_days": None, "excluded_exercises": []})
    _, replies = chat(generator, "hmm", provider=MockProvider([empty]), state=state)
    assert state.profile == before and "Não consegui" not in replies[0]


def test_generic_cardio_request_adds_cardio_at_the_end(generator):
    state, _ = chat(generator, GYM)
    add = nlu("include_exercise", slot_updates={"preferred_exercises": ["cardio"]})
    _, replies = chat(generator, "podes incluir cardio no fim?",
                      provider=MockProvider([add]), state=state)
    assert "substituir" in replies[0] and "Não consegui" not in replies[0]
    chat(generator, "sim", state=state)
    for session in state.plan.sessions:
        assert generator.by_id[session.exercises[-1].exercise_id].movement_pattern == "cardio"


def test_model_receives_history_and_updates_only_new_information(generator):
    echo = nlu("create_plan", slot_updates={
        "training_goal": "hypertrophy", "training_location": "full_gym",
        "available_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
        "session_duration_minutes": 90, "training_preferences": ["cardio"]})
    provider = MockProvider([echo, nlu("provide_information", slot_updates={"experience_level": "intermediate"})])
    state, replies = chat(generator, "quero um plano...", "sou intermédio", provider=provider)
    assert state.profile.experience_level == "intermediate" and state.plan
    assert state.profile.training_preferences == ["cardio"]
    assert [m["role"] for m in provider.calls[-1][1]] == ["user", "assistant", "user"]
    assert provider.calls[-1][1][-1]["content"] == "sou intermédio"
