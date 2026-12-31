"""Operações disponíveis e interpretação de recurso quando a extração pelo LLM falha."""
import re
from datetime import date

from src.dialogue import fallback_nlu
from src.models.conversation import Intent as I, NLUResult
from src.models.user_profile import Weekday
from src.services.exercise_service import normalize

EDITS = {I.UNDO_CHANGE, I.SWAP_SESSIONS, I.CHANGE_SESSION_DURATION, I.REPLACE_EXERCISE}
READS = {I.SHOW_HISTORY, I.SHOW_VERSION, I.COMPARE_VERSIONS, I.SUGGEST_ALTERNATIVES,
         I.SHOW_NEXT_SESSION, I.SHOW_PROFILE, I.EXERCISE_TECHNIQUE, I.LIST_EXERCISES}
OPERATIONS = EDITS | READS
REGIONS = {
    "legs": {"quads", "hamstrings", "glutes", "calves", "adductors", "abductors"},
    "arms": {"biceps", "triceps", "forearms"},
    "shoulders": {"front_delts", "side_delts", "rear_delts"},
    "back": {"upper_back", "lower_back", "lats"},
    "core": {"abs", "obliques", "lower_back"},
}
MUSCLES = {"peito": "chest", "costas": "back", "dorsais": "lats", "pernas": "legs",
           "perna": "legs", "bracos": "arms", "ombros": "shoulders", "core": "core",
           "biceps": "biceps", "triceps": "triceps", "abdominais": "abs", "antebracos": "forearms",
           "quadriceps": "quads", "gluteos": "glutes", "gemeos": "calves", "lombares": "lower_back",
           "posteriores da coxa": "hamstrings", "adutores": "adductors", "abdutores": "abductors"}


def catalog_followup(text):
    match = re.fullmatch(r"(?:e |agora )?(?:os |as )?(?:de |do |da |dos |das |para as |para os |para )?(.+)", text)
    if match and match[1] in MUSCLES:
        return _result(I.LIST_EXERCISES, target_muscle=MUSCLES[match[1]])


DAY = r"\b(" + "|".join(fallback_nlu.DAYS) + r"|hoje|amanha)\b(?! (?:opcao|alternativa|vez))(?: feira)?"
REPLACE = r"\b(?:troca|trocar|troques|substitui|substituir|substituas|substituires)\b"
UNDO = (r"\b(?:desfaz|desfazer|desfacas|desfaca|desfazes|desfazeres|reverte|reverter|recua|"
        r"volta(?:r)? (?:atras|a versao anterior)|recupera(?:r)? a versao anterior|anul\w* (?:a |o )?(?:ultima |ultimo )?"
        r"(?:alteracao|mudanca|edicao|troca|passo))\b")
DELETE = (r"\b(?:apaga|apagar|apagues|elimina|eliminar|remove|remover|reinicia|reiniciar|"
          r"limpa|limpar|exclui|excluir)\s+(?:(?:o|meu|este|esse|todo|atual)\s+){0,4}plano\b")


def days_in(text):
    today = date.today().weekday()
    names = {**fallback_nlu.DAYS, "hoje": list(Weekday)[today],
             "amanha": list(Weekday)[(today + 1) % 7]}
    return [Weekday(names[m[1]]) for m in re.finditer(DAY, text)]


def _result(intent, **fields):
    return NLUResult(intents=[intent], **fields)


def _replacement(text, model, day, intent):
    source, target = model.target_exercise, model.replacement_exercise
    equipment = model.replacement_equipment
    if re.search(REPLACE, text):
        body = re.split(REPLACE, text, maxsplit=1)[-1]
        body = re.sub(r"(?:\b(?:no|do) treino )?(?:\b(?:de|da|do|na|no|a|em) )?" + DAY, "", body)
        parts = re.split(r"\b(?:por|pelo|pela)\b", " ".join(body.split()), maxsplit=1)
        name = re.sub(r"^(?:o|a|os|as|um|uma) ", "", parts[0].strip())
        relative = re.search(r"\b(?:primeiro|segundo|terceiro|ultimo|penultimo|esse|este)\b", name)
        if name and (not source or (len(parts) == 2 and not relative)):
            source = name
        if len(parts) == 2:
            target = re.sub(r"^(?:um|uma|o|a) ", "", parts[1].strip())
            equipment = None
    if target:
        item = re.sub(r"^(?:(?:outro )?exercicio |alternativa )?(?:com |de )?", "", normalize(target))
        for pattern, code in fallback_nlu.EQUIPMENT.items():
            if re.fullmatch(pattern, item):
                target, equipment = None, code
                break
    if re.search(r"\b(?:por (?:um )?outro|por outra|por qualquer outro)\b", text):
        target = equipment = None
        if re.search(REPLACE + r" por\b", text):
            source = None
    return _result(intent, target_day=day, target_exercise=source,
                   replacement_exercise=target, replacement_equipment=equipment)


def interpret(message, model, state=None):
    """Normaliza campos explícitos e aplica limites de autorização mesmo em modo mock."""
    text = normalize(message).strip(" .!?\\")
    intents = set(model.intents)
    if cardio := fallback_nlu.cardio_request(normalize(message)):
        parsed = fallback_nlu.interpret(message)
        if parsed.slot_updates._invalid or parsed.slot_updates.cardio_minutes is None:
            return parsed
        fields = model.slot_updates.changes()
        # Um pedido isolado não muda os dias, a frequência ou o tempo total.
        if not fallback_nlu.duration(cardio[1]):
            fields.pop("session_duration_minutes", None)
        if not fallback_nlu.weekdays(text):
            fields.pop("available_days", None)
        if not re.search(r"\b(?:dias?|vezes|treinos?|sessao|sessoes) por semana\b", text):
            fields.pop("sessions_per_week", None)
        fields.update(parsed.slot_updates.changes())
        return _result(I.CREATE_PLAN if I.CREATE_PLAN in parsed.intents else I.PROVIDE_INFORMATION,
                       slot_updates=fields)
    days = days_in(text)
    day = days[0] if days else model.target_day
    if state and state.pending_edit and (text.isdecimal() or re.fullmatch(
            r"(?:(?:na|no|de) )?" + DAY, text)):
        return state.pending_edit
    if state and state.replacement and state.replacement.suggestions:
        option = re.fullmatch(r"(?:a |o |escolho a )?(\d+|primeira|segunda|terceira)(?: opcao)?", text)
        if option:
            n = {"primeira": 1, "segunda": 2, "terceira": 3}.get(option[1])
            n = n or int(option[1])
            if 1 <= n <= len(state.replacement.suggestions):
                return _result(I.REPLACE_EXERCISE,
                               replacement_exercise=state.replacement.suggestions[n-1])
            return _result(I.SUGGEST_ALTERNATIVES)
    if state and state.replacement and re.fullmatch(
            r"(?:(?:troca|substitui|muda|quero|escolhe) (?:por )?)?(?:um |uma )?"
            r"(?:outro|outra)(?: exercicio| alternativa)?", text):
        return _result(I.REPLACE_EXERCISE)
    if state and state.replacement and text.startswith(("por ", "pelo ", "pela ")):
        return _replacement("troca " + text, _result(I.REPLACE_EXERCISE), None, I.REPLACE_EXERCISE)
    if re.fullmatch(r"(?:cancela|cancelar|esquece|deixa estar)(?: isso| a operacao| a alteracao)?", text):
        return _result(I.CANCEL)
    if state and state.pending_edit and text == "nao":
        return _result(I.CANCEL)
    # A negação recai no gosto, não no pedido de troca.
    disliked = re.fullmatch(
        r"nao gosto (?:muito |nada |la muito )?d(?:[aeo]|aquel[ae]|ess[ae]|est[ae])s? "
        r"(.+?)[,; ]+?(?:podes |consegues |quero |podias |poderias )?"
        r"(?:trocar|substituir|troca|substitui)(?: por (.+?))?(?:,? por favor)?", text)
    if disliked:
        source = re.sub(r"(?:\b(?:de|da|do|na|no) )?" + DAY, "", disliked[1]).strip()
        target = disliked[2]
        if target and re.fullmatch(r"(?:(?:um|uma) )?outr[oa](?: exercicio| alternativa| qualquer)?", target):
            target = None
        return _result(I.REPLACE_EXERCISE, target_exercise=source, target_day=days[0] if days else None,
                       replacement_exercise=target)
    if fallback_nlu.weekdays(text) and re.search(r"\b(?:passar a treinar|passo a treinar|vou treinar|"
                          r"so posso treinar|so consigo treinar)\b", text) and not re.search(
            r"\b(?:nao|exceto|menos|plano|ou)\b", text):
        fields = model.slot_updates.changes()
        fields["available_days"] = fallback_nlu.weekdays(text)
        if not re.search(r"\b(?:dias|sessoes|vezes|treinos)\b", text):
            fields.pop("sessions_per_week", None)
        return _result(I.PROVIDE_INFORMATION, slot_updates=fields)
    if terms := fallback_nlu.exclusion_terms(text):
        return _result(I.EXCLUDE_EXERCISE, slot_updates={"excluded_exercises": terms})
    negative = re.search(r"\b(?:nao|nunca|nem)\b", text)
    hypothetical = re.match(r"^(?:como (?:posso|faco|se)|o que acontece|e se|porque queres)\b", text)
    undo = re.search(UNDO, text)
    delete = re.search(DELETE, text)
    if negative and (delete or undo or re.search(REPLACE, text) or I.RESET_PLAN in intents):
        return _result(I.DENY)
    if hypothetical and (delete or undo or intents & EDITS):
        return _result(I.HELP)
    if delete and (undo or re.search(r"\b(?:ou|se|talvez|ultima alteracao|versao)\b", text)):
        return _result(I.UNKNOWN)
    if undo:
        return _result(I.UNDO_CHANGE)
    if delete:
        return _result(I.RESET_PLAN)
    if re.fullmatch(r"(?:mostra|mostrar|quero ver|ver)(?: me)? (?:o |o meu )?plano(?: todo| completo)?(?: outra vez)?", text):
        return _result(I.SHOW_PLAN)
    if days and not re.search(r"\b(?:alternativas?|trocar|substituir|tecnica|versao)\b", text) and re.search(
            r"\b(?:mostra|mostrar|ver|consulta|qual e o treino|que treino tenho)\b", text):
        return _result(I.SHOW_DAY, target_day=day)
    if re.search(r"\b(?:compara|diferencas?|o que mudou)\b", text) and "vers" in text:
        version = re.search(r"\bversao ([1-9]\d*)", text)
        return _result(I.COMPARE_VERSIONS, target_version=int(version[1]) if version else model.target_version)
    if re.search(r"\b(?:historico|versoes anteriores|lista de versoes|versao atual)\b", text):
        return _result(I.SHOW_HISTORY)
    if found := re.search(r"\bversao (\d+)\b", text):
        if int(found[1]) > 0:
            return _result(I.SHOW_VERSION, target_version=int(found[1]))
    if re.search(r"\b(?:proximo treino|proxima sessao)\b", text):
        return _result(I.SHOW_NEXT_SESSION)
    if re.search(r"\b(?:mostra|ver|consulta|qual e) (?:me )?(?:o )?(?:meu )?perfil\b", text):
        return _result(I.SHOW_PROFILE)
    if re.search(r"\b(?:hoje|amanha)\b", text) and (
            re.search(r"\b(?:mostra|mostrar|ver|qual|que treino)\b", text)
            or text in ("treino de hoje", "treino de amanha")):
        return _result(I.SHOW_DAY, target_day=day)
    if negative and intents & EDITS:
        return _result(I.DENY)
    if re.search(r"\b(?:alternativas?|em vez de|posso substituir|posso trocar)\b", text) and (
            "?" in message or "alternativa" in text):
        term = re.split(r"\b(?:ao|a|para|em vez de|substituir|trocar)\s+", text, maxsplit=1)[-1]
        term = re.sub(r"(?:\b(?:de|da|do|na|no|em) )?" + DAY, "", term).strip()
        return _result(I.SUGGEST_ALTERNATIVES, target_day=day,
                       target_exercise=term if text.startswith("que alternativas tenho ao ") else
                       (model.target_exercise or (term if term != text else None)))
    if found := re.match(r"como (?:se faz|fazer|faco|executar|executo) (?:o |a |as |os )?(.+)", text):
        return _result(I.EXERCISE_TECHNIQUE, target_exercise=model.target_exercise or found[1])
    if re.search(r"\b(?:lista|mostra|catalogo|quais|que)\b.*\bexercicios\b", text) and not days:
        muscle = next((v for k, v in MUSCLES.items() if re.search(rf"\b{k}\b", text)), None)
        if muscle or text in ("lista de exercicios", "lista os exercicios", "mostra os exercicios"):
            return _result(I.LIST_EXERCISES, target_muscle=muscle or model.target_muscle)
    if negative:
        return _result(I.DENY) if I.RESET_PLAN in intents else model
    if len(intents & EDITS) > 1 or (intents & EDITS and intents & READS):
        return _result(I.UNKNOWN)
    if model.requires_clarification and intents & EDITS and not re.search(REPLACE, text):
        return _result(I.UNKNOWN)
    if re.search(REPLACE, text) and re.search(r"\bpor\b", text) and not re.search(
            r"\b(?:plano|treinos?|sessao|semana|dias|objetivo|frequencia)\b", text):
        return _replacement(text, model, day, I.REPLACE_EXERCISE)
    if len(days) >= 2 and re.search(r"\b(?:troca|trocar|mudar|muda|passa|passar|inverte|inverter)\b", text):
        return _result(I.SWAP_SESSIONS, target_day=day, second_day=days[1] if len(days) == 2 else None)
    if I.SWAP_SESSIONS in intents or re.search(REPLACE + r" (?:o |a )?(?:treino|sessao)\b", text):
        return _result(I.SWAP_SESSIONS, target_day=day, second_day=model.second_day)
    if (I.CHANGE_SESSION_DURATION in intents or
            (days and re.search(r"\b(?:reduz|reduzir|encurta|encurtar|limita|limitar|diminui|diminuir)\b", text))):
        minutes = fallback_nlu.duration(text) or model.target_minutes
        if fallback_nlu.choices(text, None) or len(days) > 1 or (minutes and minutes > 999):
            minutes = None
        return _result(I.CHANGE_SESSION_DURATION, target_day=day, target_minutes=minutes)
    if I.SUGGEST_ALTERNATIVES in intents:
        return _replacement(text, model, day, I.SUGGEST_ALTERNATIVES)
    if I.REPLACE_EXERCISE in intents or (re.search(REPLACE, text)
            and not re.search(r"\b(?:plano|semana|dias|treinos|objetivo|frequencia)\b", text)):
        return _replacement(text, model, day, I.REPLACE_EXERCISE)
    if I.RESET_PLAN in intents:
        return _result(I.UNKNOWN)
    return model
