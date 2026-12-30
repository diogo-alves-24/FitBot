"""Interpretador mínimo em pt-PT, usado quando o LLM falha ou em modo `mock`.
Cobre respostas curtas e frases comuns; não substitui um LLM."""
import re

from src.models.conversation import NLUResult
from src.services.exercise_service import normalize

NUMBERS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}
NUM = r"(\d+|" + "|".join(NUMBERS) + ")"
GOALS = {r"hipertrofia|massa muscular|musculo": "hypertrophy", r"\bforca\b": "strength",
         r"resistencia muscular": "muscular_endurance", r"emagrec|perder peso": "weight_loss",
         r"condicao fisica|forma fisica|manter": "general_fitness"}
LEVELS = {r"iniciante|principiante|nunca treinei|comecar": "beginner",
          r"intermedi": "intermediate", r"avancad": "advanced"}
LOCATIONS = {r"ginasio": "full_gym", r"sem equipamento": "home_no_equipment",
             r"\bcasa\b": "home_equipment", r"exterior|ar livre|parque": "outdoor"}
DAYS = {"segunda": "monday", "terca": "tuesday", "quarta": "wednesday", "quinta": "thursday",
        "sexta": "friday", "sabado": "saturday", "domingo": "sunday"}
EQUIPMENT = {r"halteres?": "dumbbells", r"\bbanco\b": "bench", r"\bbarra\b(?! de elevac)": "barbell",
             r"barra de elevac\w+": "pull_up_bar", r"elasticos?|\bbandas?\b": "resistance_bands",
             r"kettlebells?": "kettlebell"}


def _number(value: str) -> int:
    return NUMBERS.get(value) or int(value)


def _first(table: dict, text: str):
    return next((value for pattern, value in table.items() if re.search(pattern, text)), None)


def interpret(message: str, pending_slot: str | None = None) -> NLUResult:
    text = normalize(message)
    intents, updates, removals, extra = [], {}, {}, {}
    exact = {r"(ola|bom dia|boa tarde|boa noite)\b.*": "greet", r"(sim|claro|ok|confirmo)": "confirm",
             r"nao( obrigad[oa])?": "deny", r"(adeus|ate logo|xau)": "goodbye",
             r"(cancela|cancelar|esquece)\b.*": "cancel", r"(ajuda|help)": "help"}
    intents += [name for pattern, name in exact.items() if re.fullmatch(pattern, text)]
    if re.search(r"nao quero (alterar|mudar)", text):
        return NLUResult(intents=["deny"])
    if re.search(r"o que (e|significa)|\bporque\b|\?$", text) and not re.search(r"podes|consegues", text):
        if re.search(r"porque", text):
            exercise = re.search(r"(?:escolheste|incluiste) (?:o |a )?(.+?)\??$", text)
            if exercise and exercise.group(1) not in ("este exercicio", "esta divisao"):
                return NLUResult(intents=["explain_exercise"], target_exercise=exercise.group(1))
            return NLUResult(intents=["explain_plan"])
        return NLUResult(intents=["ask_training_question"])
    if re.search(r"(apaga|apagar|reinicia)\w* (o )?(meu )?plano", text):
        return NLUResult(intents=["reset_plan"])

    day_found = [code for name, code in DAYS.items() if re.search(rf"\b{name}s?\b", text)]
    if re.search(r"\b(mostra|ver)\b|qual e o treino", text):
        if day_found:
            return NLUResult(intents=["show_day"], target_day=day_found[0])
        return NLUResult(intents=["show_plan"])
    if re.search(r"(quero|cria|faz|gera)\w*.*\bplano\b", text):
        intents.append("create_plan")

    for field, table in (("training_goal", GOALS), ("experience_level", LEVELS),
                         ("training_location", LOCATIONS)):
        if value := _first(table, text):
            updates[field] = value
    if day_found:
        updates["available_days"] = day_found
    if found := re.search(rf"\b{NUM} (dias|vezes|treinos|sessoes)\b", text):
        updates["sessions_per_week"] = _number(found.group(1))
    if found := re.search(r"\b(\d+) ?(min|minutos)\b", text):
        updates["session_duration_minutes"] = int(found.group(1))
    elif re.search(r"\b(uma|1) ?(hora|h)\b", text):
        updates["session_duration_minutes"] = 90 if "e meia" in text else 60

    negated = re.search(r"nao tenho (.+)", text)
    items = [code for pattern, code in EQUIPMENT.items() if re.search(pattern, text)]
    if items and negated:
        removals["available_equipment"] = items
    elif items:
        updates["available_equipment"] = items
    if found := re.search(r"ja nao quero excluir (?:o |a |os |as )?(.+)", text):
        removals["excluded_exercises"] = [found.group(1)]
    elif found := re.search(r"nao (?:quero|gosto de) (?:fazer )?(?:o |a |os |as )?(.+)", text):
        updates["excluded_exercises"] = [found.group(1)]
        intents.append("exclude_exercise")

    bare = re.fullmatch(NUM, text)
    if bare and pending_slot in ("sessions_per_week", "session_duration_minutes"):
        updates[pending_slot] = _number(bare.group(1))
    if pending_slot == "available_equipment" and re.fullmatch(r"nenhum|nada", text):
        updates["training_location"] = "home_no_equipment"
    if updates or removals:
        intents.append("provide_information")
    return NLUResult(intents=intents or ["unknown"], slot_updates=updates,
                     list_removals=removals, **extra)
