"""Cenários de regressão sem rede ou modelos externos."""
import re

import pytest

from src.dialogue import fallback_nlu, safety
from src.dialogue.dialogue_manager import DialogueManager
from src.dialogue.response_generator import warmup
from src.llm.mock_provider import MockProvider
from src.models.conversation import ConversationState
from src.planner.local_search import improve, quality
from src.planner.plan_validator import validate_plan
from src.services.exercise_service import DatasetError, parse_dataset


@pytest.mark.parametrize("message, expected", [
    ("Tenho dezassete anos", "minor"),
    ("É para a minha filha de 14 anos", "minor"),
    ("Sou menor de idade", "minor"),
    ("Idade: 16", "minor"),
    ("Treino há 4 anos", None),
    ("Tenho 15 anos de experiência", None),
    ("Tenho 18 anos", None),
    ("Sem dores nem lesões", None),
    ("Não tenho dores, mas tenho asma", "health"),
    ("Sinto um aperto no peito", "health"),
])
def test_screening(message, expected):
    assert safety.check(message) == expected


def test_preference_extraction():
    fields = fallback_nlu.interpret(
        "Prefiro pesos livres e compostos, com foco nos glúteos e cardio").slot_updates
    assert set(fields.training_preferences) == {"free_weights", "compound", "cardio"}
    assert fields.priority_muscle_groups == ["glutes"]


def test_generic_cardio_is_mandatory(generator, make_profile):
    profile = make_profile(training_preferences=["cardio"])
    plan = generator.generate(profile).plan
    assert all(generator.by_id[s.exercises[-1].exercise_id].exercise_type == "cardio"
               for s in plan.sessions)
    plan.sessions[0].exercises.pop()
    report = validate_plan(plan, profile, generator.by_id, generator.rules)
    assert any(err.startswith("cardio_required") for err in report.errors)


def test_local_improvement_for_missing_priority(generator, make_profile):
    base = make_profile(sessions_per_week=1, session_duration_minutes=60)
    original = generator.generate(base).plan
    session = original.sessions[0]
    # Abrir uma vaga acessória sem alterar os movimentos obrigatórios.
    from src.planner.volume_manager import session_seconds
    session.exercises = session.exercises[:3]
    session.estimated_duration_seconds = session_seconds(session.exercises, generator.by_id, generator.rules)
    profile = make_profile(sessions_per_week=1, priority_muscle_groups=["calves"])
    args = (profile, generator.by_id, generator.rules, set())
    assert validate_plan(original, profile, generator.by_id, generator.rules).is_valid
    better, trace = improve(original, profile, generator.exercises, generator, {}, set(), rounds=1)
    assert trace and quality(better, *args) > quality(original, *args)
    assert len(original.sessions[0].exercises) == 3
    report = validate_plan(better, profile, generator.by_id, generator.rules)
    assert report.is_valid and report.direct_sets["calves"] > 0


def test_warmup_uses_session_budget(generator, make_profile):
    for session in generator.generate(make_profile()).plan.sessions:
        text = warmup(session, generator.by_id)
        assert sum(map(int, re.findall(r"(\d+) s\b", text))) == session.warmup_seconds
        assert any(generator.by_id[p.exercise_id].name.pt_PT in text for p in session.exercises)


def test_alternative_confirmation(generator, make_profile):
    profile = make_profile()
    original = generator.generate(profile).plan
    state = ConversationState(profile=profile, plan=original)
    bot = DialogueManager(MockProvider(), generator)
    bot.handle(state, "Cria um plano alternativo")
    assert state.plan == original and state.alternative
    assert state.alternative.plan.sessions != original.sessions
    bot.handle(state, "Não")
    assert state.plan == original and not state.revisions
    bot.handle(state, "Cria um plano alternativo")
    candidate = state.alternative.plan.model_copy(deep=True)
    bot.handle(state, "Sim")
    assert state.plan.sessions == candidate.sessions
    assert state.revisions[-1].plan == original


def test_bad_catalog_metadata(generator):
    row = generator.by_id["push_up"].model_dump(mode="json")
    row.update(alternatives=[], equipment_options=[["bench"]])
    with pytest.raises(DatasetError, match="exige equipamento"):
        parse_dataset([row])
