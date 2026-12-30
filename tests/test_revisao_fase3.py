"""Executar na raiz do FitBot com python -m pytest -q caminho/test_revisao_fase3.py."""
import json

import pytest

from src.dialogue.dialogue_manager import DialogueManager
from src.llm.mock_provider import MockProvider
from src.models.conversation import ConversationState

DADOS = "Hipertrofia, intermédio, segunda, quarta e sexta, 45 minutos, no ginásio"
PLANO = "Quero um plano. " + DADOS


@pytest.fixture
def conversa():
    return DialogueManager(MockProvider()), ConversationState()


def resposta(intent, **campos):
    return json.dumps({"intents": [intent], **campos})


def test_bloqueio_tambem_se_aplica_a_geracao_implicita(conversa):
    bot, estado = conversa
    bot.handle(estado, "Tenho 15 anos")
    assert estado.safety_blocked
    bot.handle(estado, DADOS)
    assert estado.plan is None


@pytest.mark.parametrize("dados", [{"training_location": "gym"}, {"excluded_exercises": 3}])
def test_valor_invalido_nao_interrompe_conversa(conversa, dados):
    bot, estado = conversa
    bot.provider = MockProvider([resposta("provide_information", slot_updates=dados)])
    assert bot.handle(estado, "informação incompleta")
    assert estado.profile.training_location is None
    assert not estado.profile.excluded_exercises


def test_correcao_invalida_preserva_dias(conversa):
    bot, estado = conversa
    bot.handle(estado, PLANO)
    dias = list(estado.profile.available_days)
    assert len(dias) == 3
    bot.handle(estado, "Afinal 12 dias")
    assert estado.profile.available_days == dias


def test_mudar_local_durante_confirmacao(conversa):
    bot, estado = conversa
    bot.handle(estado, PLANO)
    original = estado.plan
    assert original
    bot.handle(estado, "Afinal 60 minutos")
    assert estado.awaiting_confirmation == "replace"
    bot.handle(estado, "Agora treino em casa")
    bot.handle(estado, "sim")
    assert estado.plan == original
    assert estado.pending_slot == "available_equipment"


def test_apagar_limpa_referencia(conversa):
    bot, estado = conversa
    bot.handle(estado, PLANO)
    assert estado.profile.current_plan_id
    bot.handle(estado, "Apaga o plano")
    bot.handle(estado, "sim")
    assert estado.plan is None
    assert estado.profile.current_plan_id is None


def test_duracao_ambigua_nao_e_assumida(conversa):
    bot, estado = conversa
    bot.provider = MockProvider([resposta(
        "create_plan", requires_clarification=True,
        ambiguous_fields=["session_duration_minutes"],
        slot_updates=dict(training_goal="strength", experience_level="intermediate",
                          sessions_per_week=3, training_location="full_gym",
                          session_duration_minutes=45))])
    bot.handle(estado, "Plano de força, intermédio, 3 dias no ginásio, 45 ou 60 minutos")
    assert estado.plan is None
    assert estado.profile.session_duration_minutes is None


def test_exclusao_com_ponto_final(conversa):
    bot, estado = conversa
    bot.handle(estado, "Não quero fazer agachamentos.")
    assert estado.profile.excluded_exercises


def test_negacao_parcial(conversa):
    bot, estado = conversa
    bot.handle(estado, "Treino em casa. Tenho halteres mas não tenho banco")
    assert estado.profile.available_equipment == ["dumbbells"]


def test_consulta_de_dia_com_interrogacao(conversa):
    bot, estado = conversa
    bot.handle(estado, PLANO)
    esperado = bot.handle(estado, "Mostra o treino de segunda")
    assert bot.handle(estado, "Qual é o treino de segunda?") == esperado
