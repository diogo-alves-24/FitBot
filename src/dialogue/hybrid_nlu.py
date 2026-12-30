"""Combina uma extração validada com evidência explícita da mesma mensagem."""
import re

from src.dialogue import fallback_nlu
from src.models.conversation import Intent, NLUResult, SlotUpdates
from src.services.exercise_service import normalize


def combine(message: str, model: NLUResult, pending: str | None = None) -> NLUResult:
    text = normalize(message).strip(" .!")
    rules = fallback_nlu.interpret(message, pending)
    intents = set(model.intents)
    direct = set(rules.intents)
    if direct & {Intent.CANCEL, Intent.DENY}:
        return rules
    if direct == {Intent.SHOW_DAY} and rules.target_day and "nao" not in text.split():
        return rules
    if re.fullmatch(r"o que (?:e|significa) .+", text):
        return rules
    if re.fullmatch(r"ja nao quero excluir .+", text) and not re.search(r"[,;]|\bmas\b", text):
        return rules
    if re.fullmatch(r"nao (?:quero fazer|gosto de) [\w ]+", text):
        return rules
    if model.slot_updates._invalid:
        return model
    if re.fullmatch(r"porque (?:escolheste|usaste) (?:esta|essa) divisao\??", text):
        return rules
    # Números com unidade explícita prevalecem mesmo fora dos limites.
    # A validação devolve o erro em vez de aceitar uma frequência inventada.
    if re.fullmatch(rf"(?:afinal |agora |so )?(?:(?:consigo|posso) treinar |treino )?"
                    rf"{fallback_nlu.NUM} (?:dias?|vez(?:es)?|sessoes|minutos|min)(?: por semana)?", text):
        return rules
    if (re.fullmatch(r"nao tenho [\w ]+", text) and rules.list_removals
            and not rules.slot_updates.changes() and not re.search(r"\b(?:mas|ou|se)\b", text)):
        return rules
    if model.slot_removals:
        return model
    if direct & {Intent.ASK_TRAINING_QUESTION, Intent.EXPLAIN_EXERCISE, Intent.EXPLAIN_PLAN}:
        return model
    if re.search(r"\b(?:nao tenho|sem)\b", text) and rules.list_removals.get("available_equipment"):
        if not re.search(r"\?|\b(?:se|ou)\b", text):
            return _equipment(model, rules)
    if re.search(r"\b(?:nao|exceto|menos|nunca)\b", text) and "nunca treinei" not in text:
        return model
    if model.list_removals:
        return model
    # Uma enumeração de dias isolada descreve disponibilidade. A consulta
    # contextual "e quarta?" já é resolvida pelo gestor antes de chamar o modelo.
    days = fallback_nlu.weekdays(text)
    tokens = set(text.replace(",", " ").split())
    if days and tokens <= set(fallback_nlu.DAYS) | {"a", "as", "e", "ate", "de", "feira"}:
        return rules
    if re.fullmatch(r"(?:treino |vou treinar |tenho equipamento )?em casa(?: com equipamento)?", text):
        return rules
    if intents - {Intent.PROVIDE_INFORMATION, Intent.MODIFY_PLAN, Intent.CREATE_PLAN,
                  Intent.UNKNOWN, Intent.SHOW_DAY}:
        return model
    if "?" in text and not rules.requires_clarification:
        return model
    if Intent.SHOW_DAY in intents:
        if len(days) == 1 and not re.search(r"\b(?:treino|posso|disponivel)\b", text):
            return NLUResult(intents=["show_day"], target_day=days[0])
        if not days:
            return model
    if re.search(r"\bou\b", text) and not rules.requires_clarification:
        return model
    fields = list(dict.fromkeys((model.ambiguous_fields if model.requires_clarification else [])
                                + rules.ambiguous_fields))
    # Não transformar uma correção parcial num pedido de criação.
    data = model.slot_updates.changes()
    found = rules.slot_updates.changes()
    for key, value in found.items():
        if key == "available_equipment" and not (
                pending == key or re.search(r"\b(?:tenho|uso|com|disponho)\b", text)):
            continue
        if key in {"preferred_exercises", "excluded_exercises"}:
            continue
        data.setdefault(key, value)
    if "session_duration_minutes" in found and re.search(r"\bquartos? de hora\b", text):
        data["session_duration_minutes"] = found["session_duration_minutes"]
    if "pull_up_bar" in found.get("available_equipment", []) and "available_equipment" in data:
        items = data["available_equipment"]
        if "barbell" not in found["available_equipment"]:
            items = [item for item in items if item != "barbell"]
        data["available_equipment"] = list(dict.fromkeys(items + ["pull_up_bar"]))
    if days and "available_days" in found and "ou" not in text.split():
        data["available_days"] = days
    for field in fields:
        data.pop(field, None)
    if "sessions_per_week" in found and not days and not re.search(
            r"semana inteira|fim de semana|dias uteis|todos os dias", text):
        data.pop("available_days", None)
    if not data and not fields:
        return model
    labels = model.intents
    if Intent.CREATE_PLAN in direct:
        labels = [Intent.CREATE_PLAN]
    elif Intent.SHOW_DAY in intents or Intent.UNKNOWN in intents or (
            Intent.CREATE_PLAN in intents and not re.search(r"\b(?:plano|rotina|programa)\b", text)
            and Intent.PROVIDE_INFORMATION in direct):
        labels = [Intent.PROVIDE_INFORMATION]
    return model.model_copy(update=dict(slot_updates=SlotUpdates(**data), intents=labels,
                                        target_day=None, ambiguous_fields=fields,
                                        requires_clarification=bool(fields)))


def _equipment(model, rules):
    data = model.slot_updates.changes()
    removed = rules.list_removals["available_equipment"]
    positive = rules.slot_updates.available_equipment or []
    items = [v for v in data.get("available_equipment", []) if v not in removed]
    if items or positive:
        data["available_equipment"] = list(dict.fromkeys(items + positive))
    else:
        data.pop("available_equipment", None)
    removals = model.list_removals | {"available_equipment": removed}
    return model.model_copy(update=dict(slot_updates=SlotUpdates(**data), list_removals=removals))
