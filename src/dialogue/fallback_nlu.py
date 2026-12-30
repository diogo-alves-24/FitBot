"""Interpretador mínimo em pt-PT, usado quando o LLM falha ou em modo `mock`.
Cobre respostas curtas e frases comuns; não substitui um LLM."""
import re

from src.models.conversation import NLUResult
from src.services.exercise_service import normalize

NUMBERS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}
NUM = r"(\d+|" + "|".join(NUMBERS) + ")"
GOALS = {r"hipertrofia|massa muscular|musculo": "hypertrophy", r"\bforca\b|mais forte": "strength",
         r"resistencia muscular": "muscular_endurance", r"emagrec|perder peso|baixar de peso": "weight_loss",
         r"condicao fisica|forma fisica|manter a forma": "general_fitness"}
LEVELS = {r"iniciante|principiante|nunca treinei|comecar": "beginner",
          r"intermedi": "intermediate", r"avancad": "advanced"}
LOCATIONS = {r"ginasio": "full_gym", r"sem equipamento": "home_no_equipment",
             r"\bcasa\b": "home_equipment", r"exterior|ar livre|parque": "outdoor"}
DAYS = {"segunda": "monday", "terca": "tuesday", "quarta": "wednesday", "quinta": "thursday",
        "sexta": "friday", "sabado": "saturday", "domingo": "sunday"}
EQUIPMENT = {r"\bhalter(?:es)?\b": "dumbbells", r"\bbanco\b": "bench", r"\bbarra\b(?! de elevac)": "barbell",
             r"barra de elevac\w+": "pull_up_bar", r"elasticos?|\bbandas?\b": "resistance_bands",
             r"kettlebells?": "kettlebell"}


def _number(value: str) -> int:
    return NUMBERS.get(value) or int(value)


def _first(table: dict, text: str):
    return next((value for pattern, value in table.items() if re.search(pattern, text)), None)


def weekdays(text: str) -> list[str]:
    """Expande intervalos inclusivos, mesmo quando atravessam o domingo."""
    names = list(DAYS)
    pattern = r"\b(" + "|".join(names) + r")s?\b(?! (?:opcao|alternativa|serie|vez))"
    matches = list(re.finditer(pattern, text))
    days = []
    for i, match in enumerate(matches):
        if i and re.fullmatch(r"(?: feira)? (?:a|ate|ate a) ",
                              text[matches[i-1].end():match.start()]):
            start, end = names.index(matches[i-1][1]), names.index(match[1])
            days.extend(DAYS[names[(start+n) % 7]] for n in range(1, (end-start) % 7))
        days.append(DAYS[match[1]])
    return list(dict.fromkeys(days))


def duration(text: str) -> int | None:
    """Converte horas e frações explícitas, incluindo durações compostas."""
    if match := re.search(r"\b(um|1|dois|2|tres|3) quartos? de hora\b", text):
        return 15 * _number(match[1])
    if match := re.search(r"\b(uma|1|duas|2|tres|3) ?(?:horas?|h)(?: e | ?)(meia|\d{1,2})\b", text):
        return _number(match[1]) * 60 + (30 if match[2] == "meia" else int(match[2]))
    if match := re.search(r"\b(\d+) ?(?:min|minutos)\b", text):
        return int(match[1])
    if re.search(r"\bmeia hora\b", text):
        return 30
    if match := re.search(r"\b(uma|1|duas|2|tres|3) ?(?:horas?|h)\b", text):
        return _number(match[1]) * 60
    return None


def choices(message: str, pending_slot: str | None) -> dict[str, list[int]]:
    text = normalize(message).strip(" .!?")
    options = {}
    for field, unit in (("session_duration_minutes", "minutos|min"),
                        ("sessions_per_week", "dias?|vez(?:es)?|treinos?|sessao|sessoes")):
        found = re.search(rf"\b(?:entre )?{NUM}(?: (?:{unit}))? (?:ou|a|e) {NUM} (?:{unit})\b", text)
        if not found and pending_slot == field:
            found = re.fullmatch(rf"{NUM} ou {NUM}", text)
        if found:
            options[field] = [_number(v) for v in found.groups()]
    return options


def interpret(message: str, pending_slot: str | None = None) -> NLUResult:
    text = normalize(message).strip(" .!")
    intents, updates, removals = [], {}, {}
    exact = {r"(ola|bom dia|boa tarde|boa noite)\b.*": "greet", r"(sim|claro|ok|confirmo)": "confirm",
             r"nao( obrigad[oa])?": "deny", r"(adeus|ate logo|xau)": "goodbye",
             r"(cancela|cancelar|esquece)\b.*": "cancel", r"(ajuda|help|podes ajudar me\??)": "help"}
    intents += [name for pattern, name in exact.items() if re.fullmatch(pattern, text)]
    if intents and intents[0] == "help":
        return NLUResult(intents=intents)
    if re.search(r"nao quero (alterar|mudar)", text):
        return NLUResult(intents=["deny"])
    if re.search(r"\bnao (?:quero apagar|apagues)\b", text):
        return NLUResult(intents=["deny"])
    if re.search(r"(apaga|apagar|reinicia)\w* (o )?(meu )?plano", text):
        return NLUResult(intents=["reset_plan"])

    day_found = weekdays(text)
    if re.search(r"\bnao (?:quero ver|mostres)\b", text):
        return NLUResult(intents=["deny"])
    if re.search(r"\b(mostra|ver|mostras)\b|qual e o treino|que treino tenho", text):
        if day_found:
            return NLUResult(intents=["show_day"], target_day=day_found[0])
        if "dia" in text or "qual e o treino" in text:
            return NLUResult(intents=["show_day"])
        return NLUResult(intents=["show_plan"])
    if text in ("explica esse exercicio", "explica o exercicio"):
        return NLUResult(intents=["explain_exercise"])
    if (re.search(r"o que (e|significa)|\bporque\b|\?$", text)
            and not re.search(r"podes|consegues", text) and not choices(text, pending_slot)):
        if re.search(r"porque", text):
            exercise = re.search(r"(?:escolheste|incluiste) (?:o |a )?(.+?)\??$", text)
            if exercise and exercise.group(1) not in ("este exercicio", "esta divisao"):
                return NLUResult(intents=["explain_exercise"], target_exercise=exercise.group(1))
            return NLUResult(intents=["explain_plan"])
        return NLUResult(intents=["ask_training_question"])
    if re.search(r"(quero|cria|faz|gera)\w*.*\bplano\b", text):
        intents.append("create_plan")

    for field, table in (("training_goal", GOALS), ("experience_level", LEVELS),
                         ("training_location", LOCATIONS)):
        if value := _first(table, text):
            updates[field] = value
    if day_found:
        if re.search(r"\b(?:nao posso|nao consigo|exceto|menos|nao treino)\b", text):
            removals["available_days"] = day_found
        else:
            updates["available_days"] = day_found
    if found := re.search(rf"\b{NUM} (dias?|vez(?:es)?|treinos?|sessao|sessoes)\b", text):
        updates["sessions_per_week"] = _number(found.group(1))
    minutes = duration(text)
    if minutes is not None:
        updates["session_duration_minutes"] = minutes

    # A negação aplica-se à oração, não a todos os objetos da mensagem.
    for clause in re.split(r"\b(?:mas|porem|e)\b(?=\s+(?:nao |tenho |sem ))|[,;]", text):
        if re.search(r"\b(?:nao quero|nao gosto|excluir)\b", clause):
            continue
        items = [code for pattern, code in EQUIPMENT.items() if re.search(pattern, clause)]
        if items:
            target = removals if re.search(r"\b(?:nao tenho|sem)\b", clause) else updates
            target.setdefault("available_equipment", []).extend(items)
    if found := re.search(r"ja nao quero excluir (?:o |a |os |as )?(.+)", text):
        removals["excluded_exercises"] = [found.group(1)]
        intents.append("include_exercise")
    elif found := re.search(r"nao (?:quero|gosto de) (?:fazer )?(?:o |a |os |as )?(.+)", text):
        updates["excluded_exercises"] = [found.group(1)]
        intents.append("exclude_exercise")

    bare = re.fullmatch(NUM, text)
    if bare and pending_slot in ("sessions_per_week", "session_duration_minutes"):
        updates[pending_slot] = _number(bare.group(1))
    if pending_slot == "available_equipment" and re.fullmatch(r"nenhum|nada", text):
        updates["training_location"] = "home_no_equipment"
    ambiguous = list(choices(message, pending_slot))
    for field in ambiguous:
        updates.pop(field, None)
    if (updates or removals or ambiguous) and not intents:
        intents.append("provide_information")
    return NLUResult(intents=intents or ["unknown"], slot_updates=updates,
                     list_removals=removals, ambiguous_fields=ambiguous,
                     requires_clarification=bool(ambiguous))
