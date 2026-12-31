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
             r"kettlebells?": "kettlebell", r"suporte para (?:a )?flexao nordica": "nordic_anchor"}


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


def cardio_request(text: str):
    """Separar a duração do bloco de cardio da duração total da sessão."""
    if "cardio" not in text or re.search(
            r"\b(?:nao|sem|retira|remove|tira|apaga|mostra|explica|devo|porque|posso|sera|como|quanto)\b", text):
        return None
    if "?" in text and not re.search(r"\b(?:podes|consegues|incluis|adicionas|acrescentas)\b", text):
        return None
    words = {"cinco": 5, "dez": 10, "quinze": 15, "vinte": 20, "trinta": 30}
    amount = rf"(?:(?:\d{{1,3}}|{'|'.join(words)}) *(?:minutos?|mins?)|meia hora|uma hora)"
    context = (r"(?:(?:apos|depois d[oa]s?|no fim d[oa]s?|no final d[oa]s?) "
               r"(?:(?:as|os|a|o|cada|todas as|todos os) )?(?:treinos?|sessao|sessoes) *)?")
    found = re.search(rf"\b({amount}) (?:de |para (?:o )?)?cardio\b", text)
    if not found:
        found = re.search(rf"\bcardio\b *{context}[:, ]*(?:(?:durante|por|de|para) )?({amount})\b", text)
    if not found:
        return None
    minutes = words.get(found[1].split()[0])
    if not minutes:
        minutes = int(number[0]) if (number := re.match(r"\d+", found[1])) else duration(found[1])
    return minutes, text[:found.start()] + " " + text[found.end():]


def choices(message: str, pending_slot: str | None) -> dict[str, list[int]]:
    text = normalize(message).strip(" .!?")
    if cardio := cardio_request(normalize(message)):
        text = cardio[1]
    options = {}
    for field, unit in (("session_duration_minutes", "minutos|min"),
                        ("sessions_per_week", "dias?|vez(?:es)?|treinos?|sessao|sessoes")):
        found = re.search(rf"\b(?:entre )?{NUM}(?: (?:{unit}))? (?:ou|a|e) {NUM} (?:{unit})\b", text)
        if not found and pending_slot == field:
            found = re.fullmatch(rf"{NUM} ou {NUM}", text)
        if found:
            options[field] = [_number(v) for v in found.groups()]
    return options


def exclusion_terms(text):
    match = re.fullmatch(r"nao (?:quero (?:fazer |incluir )?|gosto d[aeo]s? )(.+)", text)
    if not match or re.search(r"\b(?:plano|trocar|alterar|mudar|apagar|mas|podes|excluir|"
                              r"treinar|treinos?|dias?|sessoes|vezes|minutos|desfazer|"
                              r"confirmar|cancelar|substituir|continuar)\b", text):
        return []
    if not re.match(r"nao (?:quero (?:fazer|incluir)|gosto d[aeo]s?)\b", text) and (
            _first(GOALS, text) or _first(LOCATIONS, text)):
        return []
    return [re.sub(r"^(?:(?:fazer|incluir) )?(?:d?[oa]s? )?", "", term.strip())
            for term in re.split(r"\s+(?:nem|e)\s+|,\s*", match[1]) if term.strip()]


STYLES = {"maquinas": "machines", "pesos livres": "free_weights",
          "peso corporal": "bodyweight", "compostos": "compound", "isolamento": "isolation"}


def preferences(text):
    from src.dialogue.operations import MUSCLES, REGIONS

    updates = {}
    styles = []
    if re.search(r"\b(?:prefiro|quero|preferencia por|gosto de|privilegia)\b", text):
        styles = [code for label, code in STYLES.items()
                  if label in text and not re.search(rf"(?:sem|nao quero|nao gosto de) {label}", text)]
    if re.search(r"\bcardio\b", text):
        if re.search(r"\b(?:sem|nao quero|retira|remove|exclui|tira) (?:incluir |fazer |o )?cardio\b", text):
            updates["excluded_exercises"] = ["cardio"]
        elif (text == "cardio" or (not re.search(r"\b(?:porque|explica|quanto|devo|como|posso)\b", text)
              and re.search(r"\b(?:quero|inclui\w*|adiciona\w*|com|poe|por|coloca\w*|prefiro|faz\w*|acrescenta\w*)\b", text))):
            styles.append("cardio")
    if styles:
        updates["training_preferences"] = styles
    focus = re.search(r"\b(?:prioridade|priorizar|prioriza|foco|focar|enfase|dar mais atencao)\b([^.;!?]*)", text)
    if focus:
        groups = [m for name, group in MUSCLES.items() if re.search(rf"\b{name}\b", focus[1])
                  for m in sorted(REGIONS.get(group, {group}))]
        if groups:
            updates["priority_muscle_groups"] = list(dict.fromkeys(groups))
    return updates


def interpret(message: str, pending_slot: str | None = None) -> NLUResult:
    text = normalize(message).strip(" .!")
    intents, updates, removals = [], {}, {}
    if cardio := cardio_request(text):
        updates["cardio_minutes"], text = cardio
        text = text.strip(" .!?")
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

    updates.update(preferences(text))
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
            and not updates and not re.search(r"podes|consegues", text) and not choices(text, pending_slot)):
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
    elif terms := exclusion_terms(text):
        updates["excluded_exercises"] = list(dict.fromkeys(updates.get("excluded_exercises", []) + terms))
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
