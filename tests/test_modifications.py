"""Fase 4. Casos determinísticos, sem servidor nem base de dados."""
from datetime import date
import json

import pytest

from src.dialogue.dialogue_manager import DialogueManager
from src.llm.mock_provider import MockProvider
from src.models.conversation import ConversationState
from src.models.user_profile import Weekday
from src.models.workout import WorkoutPlan, WorkoutSession
from src.planner.plan_validator import validate_plan
from src.planner.volume_manager import prescribe, session_seconds


@pytest.fixture
def conversation(generator, make_profile):
    profile = make_profile(available_days=["monday", "wednesday", "friday"])
    sessions = []
    for day, focus, press in zip(profile.available_days,
                                 ["full_body_a", "full_body_b", "full_body_c"],
                                 ["barbell_bench_press", "machine_chest_press", "push_up"]):
        items = [prescribe(generator.by_id[eid], profile, generator.rules)
                 for eid in ["goblet_squat", press, "machine_row"]]
        if focus == "full_body_b":
            items.extend(prescribe(generator.by_id[eid], profile, generator.rules)
                         for eid in ["glute_bridge", "dumbbell_shoulder_press", "lat_pulldown"])
        sessions.append(WorkoutSession(
            day=day, focus=focus, exercises=items,
            estimated_duration_seconds=session_seconds(items, generator.by_id, generator.rules)))
    plan = WorkoutPlan(user_id=profile.user_id, split="full_body", sessions=sessions)
    profile.current_plan_id = plan.plan_id
    report = validate_plan(plan, profile, generator.by_id, generator.rules)
    assert report.is_valid, report.errors
    state = ConversationState(profile=profile, plan=plan, version_counter=1,
                              alternatives={"monday:barbell_bench_press": [("push_up", 0.7)]})
    bot = DialogueManager(MockProvider(), generator)
    return state, lambda message: bot.handle(state, message)


@pytest.mark.parametrize("message", [
    "Não tenho dores nem lesões", "Nunca tive lesões", "Já tenho 5 anos no ginásio",
])
def test_no_false_block(conversation, message):
    state, send = conversation
    send(message)
    assert not state.safety_blocked


@pytest.mark.parametrize("message", [
    "Magoei-me no joelho", "Fiz uma entorse", "Não tenho dores mas fiz uma entorse",
    "Tenho 15 anos de idade",
])
def test_block_before_model(conversation, generator, message):
    state, _ = conversation
    provider = MockProvider()
    DialogueManager(provider, generator).handle(state, message)
    assert state.safety_blocked and not provider.calls


@pytest.mark.parametrize("phrase,prediction", [
    ("Não gosto do supino, podes trocar?", "deny"),
    ("Agora vou passar a treinar terça e quinta", "unknown"),
    ("Não quero fazer agachamentos nem supino", "deny"),
    ("Inclui 20 minutos de cardio", "unknown"),
])
def test_model_errors_are_not_hidden_by_rules(conversation, generator, phrase, prediction, monkeypatch):
    state, _ = conversation
    old = state.plan.model_copy(deep=True)
    def forbidden(*args):
        pytest.fail("as regras foram chamadas apesar do JSON válido")
    monkeypatch.setattr("src.dialogue.dialogue_manager.interpret", forbidden)
    monkeypatch.setattr("src.dialogue.fallback_nlu.interpret", forbidden)
    monkeypatch.setattr("src.dialogue.fallback_nlu.choices", forbidden)
    bot = DialogueManager(MockProvider([json.dumps({"intents": [prediction]})]), generator)
    bot.handle(state, phrase)
    assert bot.nlu_source == "llm" and bot.last_nlu.intents == [prediction]
    assert state.plan == old and not state.awaiting_confirmation


@pytest.mark.parametrize("phrase", [
    "nao gosto muito daquela remada pendlay na segunda feira, podes trocar por outro exercicio?",
    "Não gosto muito da remada Pendlay de segunda-feira, podes substituir por outra?",
    "Não gosto dessa remada Pendlay na segunda, consegues trocar?",
])
def test_pendlay_replacement_from_model(conversation, generator, phrase):
    state, _ = conversation
    state.profile.experience_level = type(state.profile.experience_level)("advanced")
    monday = state.plan.sessions[0]
    monday.exercises[-1] = prescribe(generator.by_id["pendlay_row"], state.profile, generator.rules)
    monday.estimated_duration_seconds = session_seconds(monday.exercises, generator.by_id, generator.rules)
    old = state.plan.model_copy(deep=True)
    result = dict(intents=["replace_exercise"], target_day="monday", target_exercise="remada pendlay")
    bot = DialogueManager(MockProvider([json.dumps(result)]), generator)
    bot.handle(state, phrase)
    assert bot.nlu_source == "llm"
    assert "Remada Pendlay" in bot.provider.calls[0][0]
    assert bot.last_nlu.target_day == Weekday.MONDAY
    assert bot.last_nlu.target_exercise == "remada pendlay"
    assert bot.last_nlu.replacement_exercise is None
    assert state.plan.version == 2
    assert state.plan.sessions[0].exercises[-1].exercise_id != "pendlay_row"
    assert state.plan.sessions[1:] == old.sessions[1:]


@pytest.mark.parametrize("phrase", [
    "Inclui 20 minutos de cardio após as sessões",
    "Podes adicionar cardio no fim de cada treino durante 20 min?",
    "Quero vinte minutos de cardio depois dos treinos",
])
def test_cardio_does_not_change_session_budget(conversation, generator, phrase):
    state, _ = conversation
    result = {"intents": ["provide_information"], "slot_updates": {"cardio_minutes": 20}}
    bot = DialogueManager(MockProvider([json.dumps(result), '{"intents":["undo_change"]}']), generator)
    old = state.plan.model_copy(deep=True)
    bot.handle(state, phrase)
    assert state.awaiting_confirmation == "replace" and state.plan == old
    assert state.profile.session_duration_minutes == 60 and state.profile.cardio_minutes == 20
    reply = bot.handle(state, "sim")
    assert "20 min de cardio" in reply
    for session in state.plan.sessions:
        last = session.exercises[-1]
        assert last.exercise_id in generator.rules["continuous_cardio"]
        assert last.duration_seconds == 1200 and last.sets == 1
        assert session.estimated_duration_seconds <= 3600
    bot.handle(state, "desfaz")
    assert state.plan == old and state.profile.cardio_minutes is None


def test_two_durations_in_one_request(conversation):
    state, send = conversation
    send("Quero sessões de 75 minutos com 15 min de cardio no fim")
    assert state.profile.session_duration_minutes == 75
    assert state.profile.cardio_minutes == 15
    send("não")
    assert state.profile.session_duration_minutes == 60 and state.profile.cardio_minutes is None


def test_cardio_cannot_fit_preserves_plan(conversation):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    reply = send("Inclui 180 minutos de cardio após cada sessão")
    assert "180 minutos" in reply and state.plan == old
    assert state.profile.cardio_minutes is None and not state.awaiting_confirmation


def test_extension_requires_approval(conversation):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    prompt = send("Inclui 60 minutos de cardio após cada sessão")
    assert "prolongar" in prompt and state.plan == old
    send("não")
    assert state.plan == old and not state.revisions and state.profile.cardio_minutes is None


def test_add_cardio_to_full_week_without_rebuilding(generator, make_profile, monkeypatch):
    profile = make_profile(sessions_per_week=4, training_goal="strength",
                           session_duration_minutes=90, preferred_split="upper_lower")
    old = generator.generate(profile).plan
    state = ConversationState(profile=profile, plan=old)
    bot = DialogueManager(MockProvider(), generator)
    monkeypatch.setattr(generator, "generate", lambda *a, **kw: pytest.fail("Reconstrução indevida"))
    before = old.model_copy(deep=True)
    bot.handle(state, "Podes implementar 15 minutos de cardio no fim de cada sessão?")
    assert state.addition and state.plan == before
    bot.handle(state, "Sim")
    assert state.plan.split == before.split and state.profile.session_duration_minutes == 90
    for new, previous in zip(state.plan.sessions, before.sessions, strict=True):
        assert (new.day, new.focus) == (previous.day, previous.focus)
        assert new.exercises[:-1] == previous.exercises
        assert new.exercises[-1].duration_seconds == 900
        assert new.estimated_duration_seconds <= new.time_limit(state.profile) * 60
    assert validate_plan(state.plan, state.profile, generator.by_id, generator.rules).is_valid
    bot.handle(state, "Desfaz")
    assert state.plan == before and not state.profile.cardio_minutes


def test_named_addition_and_duplicate(conversation):
    state, send = conversation
    before = state.plan.model_copy(deep=True)
    assert "dia" in send("Adiciona prancha")
    send("segunda-feira")
    assert state.addition and state.plan == before
    send("Sim")
    assert state.plan.sessions[0].exercises[:-1] == before.sessions[0].exercises
    assert state.plan.sessions[0].exercises[-1].exercise_id == "front_plank"
    assert state.plan.sessions[1:] == before.sessions[1:]
    assert state.profile.available_days == [s.day for s in before.sessions]
    send("Adiciona prancha à segunda")
    assert not state.awaiting_confirmation and len(state.revisions) == 1


def test_only_one_day_cardio_and_atomic_failure(conversation):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    send("Adiciona 15 minutos de cardio na segunda e na terça")
    assert not state.awaiting_confirmation and state.plan == old
    send("Adiciona 15 minutos de cardio à segunda")
    send("sim")
    assert state.profile.cardio_minutes is None
    assert state.plan.sessions[0].exercises[-1].duration_seconds == 900
    assert state.plan.sessions[1:] == old.sessions[1:]


def test_validator_rejects_shortened_cardio(generator, make_profile):
    profile = make_profile(cardio_minutes=20)
    plan = generator.generate(profile).plan
    session = plan.sessions[0]
    session.exercises[-1].duration_seconds = 300
    session.estimated_duration_seconds = session_seconds(session.exercises, generator.by_id, generator.rules)
    report = validate_plan(plan, profile, generator.by_id, generator.rules)
    assert any(e.startswith("cardio_duration:") for e in report.errors)


def test_catalog_followup_reaches_model_with_history(conversation, generator):
    state, _ = conversation
    provider = MockProvider(['{"intents":["list_exercises"],"target_muscle":"chest"}',
                             '{"intents":["list_exercises"],"target_muscle":"legs"}'])
    bot = DialogueManager(provider, generator)
    bot.handle(state, "Mostra exercícios de peito")
    bot.handle(state, "e os de pernas?")
    assert len(provider.calls) == 2 and bot.nlu_source == "llm"
    system, messages, _ = provider.calls[-1]
    assert '"last_lookup": "catalog"' in system
    assert messages[0]["content"] == "Mostra exercícios de peito"
    assert messages[-1]["content"] == "e os de pernas?"
    assert bot.last_nlu.target_muscle == "legs"


@pytest.mark.parametrize("answer", ["sim", "Sim", "SIM!", " Sim. "])
def test_binary_confirmation_commits_once(conversation, generator, answer):
    state, _ = conversation
    change = '{"intents":["provide_information"],"slot_updates":{"cardio_minutes":15}}'
    provider = MockProvider([change, change])
    bot = DialogueManager(provider, generator)
    bot.handle(state, "podes adicionar 15 minutos de cardio no fim de cada sessao?")
    assert state.awaiting_confirmation == "replace"
    reply = bot.handle(state, answer)
    assert bot.nlu_source == "confirmação local" and bot.last_nlu.intents == ["confirm"]
    assert "15 min de cardio" in reply
    assert state.plan.version == 2 and state.profile.session_duration_minutes == 60
    assert not state.awaiting_confirmation and not state.previous_profile
    assert all(s.exercises[-1].duration_seconds == 900 for s in state.plan.sessions)
    assert "Não há nenhuma alteração" in bot.handle(state, "Sim")
    assert len(provider.calls) == 1 and len(state.revisions) == 1
    assert state.plan.version == 2 and not state.awaiting_confirmation


@pytest.mark.parametrize("answer", ["Não", "nao", "NÃO."])
def test_binary_denial_restores_profile(conversation, generator, answer):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    send("Afinal 75 minutos")
    assert state.awaiting_confirmation == "replace"
    bot = DialogueManager(MockProvider(['{"intents":["confirm"]}']), generator)
    bot.handle(state, answer)
    assert bot.nlu_source == "confirmação local" and bot.last_nlu.intents == ["deny"]
    assert state.plan == old and state.profile.session_duration_minutes == 60
    assert not state.previous_profile and not state.awaiting_confirmation
    assert "Não há nenhuma alteração" in bot.handle(state, "Não")
    assert not bot.provider.calls


def test_free_text_changes_proposal_before_confirmation(conversation, generator):
    state, send = conversation
    send("Afinal 80 minutos")
    old = state.plan.model_copy(deep=True)
    change = '{"intents":["provide_information"],"slot_updates":{"cardio_minutes":15}}'
    bot = DialogueManager(MockProvider([change]), generator)
    bot.handle(state, "Sim, mas adiciona 15 minutos de cardio no fim de cada sessão")
    assert bot.nlu_source == "llm" and state.plan == old
    assert state.awaiting_confirmation == "replace"
    bot.handle(state, "Sim")
    assert state.profile.session_duration_minutes == 80 and state.profile.cardio_minutes == 15
    assert state.plan.version == 2 and not state.awaiting_confirmation
    assert len(bot.provider.calls) == 1


def test_read_only_request_cannot_write_profile(conversation, generator):
    state, _ = conversation
    before = state.profile.model_copy(deep=True)
    raw = '{"intents":["show_plan"],"slot_updates":{"session_duration_minutes":20}}'
    bot = DialogueManager(MockProvider([raw]), generator)
    bot.handle(state, "Mostra o plano")
    assert bot.last_nlu.slot_updates.session_duration_minutes == 20
    assert state.profile == before and not state.awaiting_confirmation


def test_review_both_durations_before_creating_week(generator):
    profile = dict(training_goal="hypertrophy", experience_level="intermediate",
                   sessions_per_week=5, session_duration_minutes=90,
                   training_location="full_gym", training_preferences=["cardio"])
    provider = MockProvider([json.dumps(dict(intents=["create_plan"], slot_updates=values))
                             for values in (profile, profile | {"cardio_minutes": 15})])
    state = ConversationState()
    bot = DialogueManager(provider, generator)
    bot.handle(state, "Plano de hipertrofia, intermédio, 5 dias por semana, cerca de 90 minutos, "
               "num ginásio. Inclui no fim de cada sessão 15 minutos de cardio")
    assert len(provider.calls) == 2 and state.profile.cardio_minutes == 15
    assert len(state.plan.sessions) == 5 and state.plan.version == 1
    assert all(s.exercises[-1].duration_seconds == 900 for s in state.plan.sessions)


def test_incomplete_catalog_does_not_dump_every_exercise(conversation, generator):
    state, _ = conversation
    incomplete = '{"intents":["list_exercises"]}'
    bot = DialogueManager(MockProvider([incomplete, incomplete]), generator)
    assert "Catálogo" not in bot.handle(state, "uma lista dos exercícios de pernas")


def test_choice_survives_filtered_catalog(conversation, generator):
    state, _ = conversation
    source = "Agachamento com barra e pausa"
    destination = "Agachamento com dois halteres"
    first = state.plan.sessions[0]
    first.exercises[0] = prescribe(generator.by_id["pause_back_squat"], state.profile, generator.rules)
    first.estimated_duration_seconds = session_seconds(first.exercises, generator.by_id, generator.rules)
    old = state.plan.model_copy(deep=True)
    lookup = dict(intents=["suggest_alternatives"], target_day="monday")
    select = dict(intents=["replace_exercise"], target_day="monday", target_exercise=source)
    provider = MockProvider([json.dumps(r) for r in (
        lookup, lookup | {"target_exercise": source},
        dict(intents=["list_exercises"]), dict(intents=["list_exercises"], target_muscle="legs"),
        select, select | {"replacement_exercise": destination})])
    bot = DialogueManager(provider, generator)
    bot.handle(state, "Que alternativas tenho ao agachamento com barra e pausa de segunda?")
    assert state.replacement.exercise_id == "pause_back_squat"
    reply = bot.handle(state, "uma lista dos exercícios de pernas")
    assert destination in reply and "Supino" not in reply
    assert state.plan == old and state.replacement.exercise_id == "pause_back_squat"
    bot.handle(state, destination)
    assert state.plan.sessions[0].exercises[0].exercise_id == "double_dumbbell_squat"
    assert state.plan.version == 2 and state.plan.sessions[1:] == old.sessions[1:]


def test_missing_destination_cannot_authorize_automatic_substitution(conversation, generator):
    state, _ = conversation
    old = state.plan.model_copy(deep=True)
    raw = json.dumps(dict(intents=["replace_exercise"], target_day="monday",
                          target_exercise="Agachamento goblet"))
    bot = DialogueManager(MockProvider([raw, raw]), generator)
    bot.handle(state, "Troca o agachamento goblet de segunda por agachamento com descida lenta")
    assert state.plan == old and not state.revisions


def test_dislike_requests_replacement(conversation):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    send("Não gosto do supino, podes trocar?")
    assert state.pending_edit and state.plan == old
    send("segunda")
    assert state.plan.sessions[0].exercises[1].exercise_id != "barbell_bench_press"
    assert state.plan.sessions[1:] == old.sessions[1:]


def test_new_availability_instead_of_swap(conversation):
    state, send = conversation
    old = state.plan.model_copy(deep=True)
    send("Agora vou passar a treinar terça e quinta")
    assert state.awaiting_confirmation == "replace" and state.plan == old
    assert state.profile.available_days == [Weekday.TUESDAY, Weekday.THURSDAY]
    assert state.profile.effective_sessions == 2
    send("não")
    assert state.profile.effective_sessions == 3 and state.plan == old


def test_exclude_two_families(conversation):
    state, send = conversation
    send("Não quero fazer agachamentos nem supino")
    assert {"barbell_back_squat", "barbell_bench_press", "goblet_squat"} <= set(
        state.profile.excluded_exercises)
    assert state.awaiting_confirmation == "replace"


def test_followup_uses_previous_exchange(generator, make_profile):
    provider = MockProvider([json.dumps({"intents": ["ask_training_question"]}),
                             "Resposta inicial", json.dumps({"intents": ["ask_training_question"]}),
                             "Explicação"])
    bot = DialogueManager(provider, generator)
    state = ConversationState(profile=make_profile())
    question = "O que significa hipertrofia?"
    bot.handle(state, question)
    assert bot.handle(state, "E porquê?") == "Explicação"
    system, messages, _ = provider.calls[-1]
    assert "intermediate" in system and "user_id" not in system
    assert [m["content"] for m in messages] == [question, "Resposta inicial", "E porquê?"]


def test_missing_required_row(conversation, generator):
    state, _ = conversation
    session = state.plan.sessions[0]
    session.exercises[-1] = prescribe(generator.by_id["glute_bridge"], state.profile, generator.rules)
    session.estimated_duration_seconds = session_seconds(session.exercises, generator.by_id, generator.rules)
    report = validate_plan(state.plan, state.profile, generator.by_id, generator.rules)
    assert any(e.startswith("required_movement:") and "horizontal_pull" in e for e in report.errors)


def test_long_sessions_and_secondary_volume(generator, make_profile):
    profile = make_profile(session_duration_minutes=90)
    plan = generator.generate(profile).plan
    report = validate_plan(plan, profile, generator.by_id, generator.rules)
    assert report.is_valid
    assert all(s.estimated_duration_seconds <= 5400 for s in plan.sessions)
    assert any(item.sets == 4 for s in plan.sessions for item in s.exercises)
    assert sum(report.weighted_sets.values()) > sum(report.direct_sets.values())


def test_replace_with_dumbbells(conversation, generator, monkeypatch):
    state, send = conversation
    monkeypatch.setattr(generator, "generate", lambda *_: pytest.fail("regenerou a semana"))
    old = state.plan.model_copy(deep=True)
    send("Substitui o supino de segunda por um exercício com halteres.")
    new = state.plan.sessions[0].exercises[1]
    assert new.exercise_id != "barbell_bench_press"
    assert any("dumbbells" in option for option in generator.by_id[new.exercise_id].equipment_options)
    assert new.score is not None
    assert state.plan.sessions[1:] == old.sessions[1:]
    assert state.revisions[0].plan == old and state.plan.version == 2
    assert state.plan.plan_id != old.plan_id
    assert state.profile.current_plan_id == state.plan.plan_id
    assert validate_plan(state.plan, state.profile, generator.by_id, generator.rules).is_valid


def test_ambiguous_request_then_day(conversation):
    state, send = conversation
    old = state.plan
    reply = send("Substitui o supino por um exercício com halteres.")
    assert "Qual" in reply and state.plan == old and not state.revisions
    send("quarta")
    assert state.plan.sessions[0] == old.sessions[0]
    assert state.plan.sessions[1] != old.sessions[1]
    assert state.pending_edit is None


def test_exact_replacement_and_undo(conversation):
    state, send = conversation
    old = state.model_copy(deep=True)
    send("Troca o supino com barra por supino com halteres")
    assert state.plan.sessions[0].exercises[1].exercise_id == "dumbbell_bench_press"
    send("Quero desfazer a última alteração.")
    assert state.profile == old.profile
    assert state.plan == old.plan and state.alternatives == old.alternatives
    assert not state.revisions


def test_swapping_days_moves_alternatives(conversation):
    state, send = conversation
    old = dict(state.plan.week())
    send("Quero trocar o treino de segunda com o de quarta.")
    week = dict(state.plan.week())
    assert week["monday"].exercises == old["wednesday"].exercises
    assert week["wednesday"].exercises == old["monday"].exercises
    assert week["friday"] == old["friday"]
    assert "wednesday:barbell_bench_press" in state.alternatives


def test_shorten_only_friday(conversation, generator):
    state, send = conversation
    old = state.plan
    send("Reduz o treino de sexta para 40 minutos.")
    assert state.profile.session_duration_minutes == 60
    assert state.plan.sessions[:2] == old.sessions[:2]
    friday = dict(state.plan.week())[Weekday.FRIDAY]
    assert friday.duration_limit_minutes == 40
    assert friday.estimated_duration_seconds <= 2400
    assert validate_plan(state.plan, state.profile, generator.by_id, generator.rules).is_valid


@pytest.mark.parametrize("message", [
    "Troca o treino de segunda com terça",
    "Troca o supino com barra por agachamento goblet",
    "Reduz o treino de sexta para 5 minutos",
    "Reduz o treino de sexta para 30 ou 45 minutos",
    "Substitui o supino de quarta por xyz",
    "Não quero trocar o supino",
])
def test_failure_is_atomic(conversation, message):
    state, send = conversation
    old = state.model_copy(deep=True)
    send(message)
    assert state.profile == old.profile and state.plan == old.plan
    assert state.alternatives == old.alternatives and not state.revisions


def test_undo_global_and_local(conversation):
    state, send = conversation
    original = state.plan
    send("Reduz o treino de sexta para 40 minutos")
    shorter = state.plan
    send("Afinal 75 minutos")
    assert state.awaiting_confirmation == "replace" and state.plan == shorter
    send("Sim")
    assert state.plan.version == 3 and state.profile.session_duration_minutes == 75
    assert "Versão 2" in send("Mostra o histórico")
    send("Desfaz")
    assert state.plan == shorter and state.profile.session_duration_minutes == 60
    send("Desfaz")
    assert state.plan == original
    send("Reduz o treino de sexta para 45 minutos")
    assert state.plan.version == 4


def test_confirmed_exclusion(conversation):
    state, send = conversation
    old = state.plan
    send("Não quero fazer supino com barra")
    assert state.plan == old and not state.revisions
    send("Sim")
    assert state.plan.sessions[1:] == old.sessions[1:]
    assert "barbell_bench_press" in state.profile.excluded_exercises
    send("Desfaz")
    assert state.plan == old and not state.profile.excluded_exercises


def test_delete_clears_session_versions(conversation):
    state, send = conversation
    send("Reduz o treino de sexta para 40 minutos")
    send("Apaga o plano")
    send("Não")
    assert state.revisions
    send("Apaga o plano")
    send("Sim")
    send("Desfaz")
    assert not state.revisions and state.plan is None and state.profile.current_plan_id is None


def test_today_rest_day(conversation, monkeypatch):
    state, send = conversation
    class Sunday:
        @staticmethod
        def today():
            return date(2026, 1, 4)
    monkeypatch.setattr("src.dialogue.operations.date", Sunday)
    reply = send("Mostra-me apenas o treino de hoje.")
    assert "Domingo" in reply and "Dia de descanso" in reply
    assert not state.revisions


def test_blocked_edits(conversation):
    state, send = conversation
    send("Reduz o treino de sexta para 40 minutos")
    old = state.plan
    send("Tenho uma lesão no ombro")
    send("Desfaz")
    send("Troca o treino de segunda com quarta")
    assert state.plan == old and len(state.revisions) == 1


@pytest.mark.parametrize("request_text", [
    "Volta atrás uma versão",
    "Anula a última alteração",
    "Quero que desfaças a última alteração que fizemos",
])
def test_wrong_reset_cannot_delete_or_undo(conversation, generator, request_text):
    state, send = conversation
    before = state.plan
    send("Reduz o treino de sexta para 30 minutos")
    assert state.plan != before
    provider = MockProvider(['{"intents":["reset_plan"],"slot_updates":{}}'])
    changed = state.plan.model_copy(deep=True)
    bot = DialogueManager(provider, generator)
    bot.handle(state, request_text)
    assert provider.calls
    assert bot.last_nlu.intents == ["reset_plan"]
    assert state.plan == changed and not state.awaiting_confirmation


def test_llm_can_identify_paraphrase(conversation, generator):
    state, _ = conversation
    old = state.plan
    raw = json.dumps(dict(intents=["swap_sessions"], slot_updates={},
                          target_day="monday", second_day="wednesday"))
    bot = DialogueManager(MockProvider([raw]), generator)
    bot.handle(state, "Faz uma permuta entre a primeira e a segunda sessão")
    assert dict(state.plan.week())["monday"].exercises == old.sessions[1].exercises
    assert state.plan.version == 2


def test_vague_reset_blocked(conversation, generator):
    state, _ = conversation
    original = state.plan
    bot = DialogueManager(MockProvider(['{"intents":["reset_plan"]}']), generator)
    bot.handle(state, "Já não sei bem o que fazer")
    assert not state.awaiting_confirmation
    bot.handle(state, "Sim")
    assert state.plan == original


def test_supersede_reset_with_query(conversation):
    state, send = conversation
    send("Apaga o plano")
    assert state.awaiting_confirmation == "reset"
    assert "Queres mesmo apagar" not in send("Mostra o plano todo outra vez")
    assert state.awaiting_confirmation is None
    send("Sim")
    assert state.plan


def test_edit_supersedes_proposal(conversation):
    state, send = conversation
    send("Afinal 75 minutos")
    assert state.awaiting_confirmation == "replace"
    send("Troca o treino de segunda com quarta")
    assert not state.awaiting_confirmation
    assert state.profile.session_duration_minutes == 60
    assert state.plan.version == 2


def test_retry_after_incompatible_target(conversation):
    state, send = conversation
    old = state.plan
    reply = send("Troca o agachamento goblet de segunda por cadeira extensora")
    assert "padrão" in reply and "Alternativas" in reply and state.plan == old
    assert state.replacement.exercise_id == "goblet_squat"
    send("Troca o agachamento goblet de segunda por elevacoes")
    assert state.plan == old
    send("Troca por outro exercício")
    assert state.plan.version == 2 and state.replacement is None
    assert state.plan.sessions[0].exercises[0].exercise_id != "goblet_squat"
    assert state.plan.sessions[1:] == old.sessions[1:]


def test_consult_alternatives_then_choose(conversation):
    state, send = conversation
    old = state.plan
    send("Que alternativas tenho ao supino com barra de segunda?")
    assert state.plan == old
    chosen = state.replacement.suggestions[0]
    send("A primeira")
    assert state.plan.sessions[0].exercises[1].exercise_id == chosen


def test_read_only_requests(conversation):
    state, send = conversation
    send("Reduz o treino de sexta para 30 minutos")
    old = state.plan
    assert "Versão 1" in send("Mostra a versão 1")
    assert "Antes" in send("Compara as versões")
    assert "Supino" in send("Lista exercícios de peito")
    assert "Erros comuns" in send("Como faço cadeira extensora?")
    assert "hipertrofia" in send("Mostra o meu perfil").lower()
    assert state.plan == old and len(state.revisions) == 1


def test_catalog_followup_and_topic_change(conversation):
    state, send = conversation
    assert "Supino" in send("Mostra todos os exercícios de peito")
    legs = send("E os de pernas?")
    assert "Agachamento" in legs and "Gémeos" in legs and "Supino" not in legs
    assert "Remada" in send("E os de costas?")
    send("Mostra o meu perfil")
    assert state.last_lookup is None


def test_technique_typo_and_repeated_name(conversation):
    state, send = conversation
    old = state.profile.model_copy(deep=True)
    for text in ("Como faço agachamento com barrra?", "agachamento com barra"):
        assert "Agachamento com barra —" in send(text)
        assert state.profile == old and state.awaiting_confirmation is None


def test_technique_clarification_does_not_change_equipment(conversation):
    state, send = conversation
    old = state.profile.model_copy(deep=True)
    send("Como faço o exercício desconhecido?")
    assert state.pending_query == "technique"
    assert "Erros comuns" in send("Agachamento com barra")
    assert state.pending_query is None and state.profile == old
    assert not state.awaiting_confirmation
    send("Agora treino em casa com halteres")
    assert state.profile.available_equipment == ["dumbbells"]
