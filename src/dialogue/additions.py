"""Pedidos de adição a um plano existente, sem reconstrução da semana."""
import re

from src.dialogue import fallback_nlu, slot_manager
from src.dialogue.operations import DAY, days_in
from src.dialogue.response_generator import T
from src.models.conversation import Intent, PlanRevision
from src.planner.plan_modifier import EditError, PlanModifier

ADD = re.compile(r"\b(?:adiciona[rs]?|acrescenta[rs]?|inclui[rs]?|insere|inserir|"
                 r"implementa[rs]?|junta[rs]?|coloca[rs]?|poe|(?<=podes )por|mete[rs]?)\b")
ALL = re.compile(r"\b(?:cada|tod[ao]s? (?:os? |as? )?|em todas as |nas |nos )\s*"
                 r"(?:treinos?|sessao|sessoes|dias?)\b")


def exercise_term(text):
    """Retira apenas a moldura do pedido, preservando o nome do catálogo."""
    body = ADD.split(text, maxsplit=1)[-1]
    body = re.sub(r"(?:\b(?:na|a|de|para|em|no) )?" + DAY, " ", body)
    body = ALL.sub(" ", body)
    body = re.sub(r"\b(?:no fim|no final|ao fim|ao final|ao plano|ao treino|"
                  r"ao meu plano|ao meu treino|no treino|na sessao|por favor)\b", " ", body)
    body = " ".join(body.strip(" ,.?").split())
    body = re.sub(r"^(?:(?:o|a|os|as|um|uma|exercicio|de|do|da|me) )+", "", body)
    return re.sub(r" (?:de|do|da|em|a|ao|na|no)$", "", body).strip(" ,")


def propose(state, generator, text, nlu=None, target=None):
    """None deixa o diálogo normal continuar. Uma falha nunca chama generate()."""
    text = re.sub(r"[, ]+sem (?:alterar|trocar|mudar|retirar|substituir|mexer|remover|gerar|refazer)\b.*$",
                  "", text.rstrip("?"))
    days = list(dict.fromkeys(days_in(text)))
    every = bool(ALL.search(text))
    minutes = total = None
    if not target:
        cardio = bool(re.search(r"\bcardio\b", text))
        explicit = ADD.search(text)
        if explicit and re.search(r"\b(?:sem|nao)\b", text[explicit.end():]):
            return "Para manter o plano, indica apenas o exercício e a sessão a que o queres adicionar."
        if re.search(r"\b(?:nao|sem|excluir|exclusao|retira|remove|troca|substitui|"
                     r"porque|como|devo|posso|quantos|explica|mostra)\b", text):
            return None
        preferred = nlu.slot_updates.preferred_exercises or []
        inclusion = Intent.INCLUDE_EXERCISE in nlu.intents and len(preferred) == 1
        if not explicit and not inclusion and not (cardio and (
                text == "cardio" or re.search(r"\b(?:quero|com|gostava|preciso)\b", text)
                or nlu.slot_updates.cardio_minutes or "cardio" in (nlu.slot_updates.training_preferences or []))):
            return None
        if nlu.intents == [Intent.UNKNOWN] and cardio and not nlu.slot_updates.changes() and explicit:
            # O modelo não confirmou a intenção. Evitar atualizar o perfil por engano.
            if not (every or days):
                return "Indica o pedido completo, por exemplo «Inclui 15 minutos de cardio em cada sessão»."
        if not explicit and re.search(r"\b(?:novo plano|plano novo|cria|gera)\b", text):
            return None
        if state.safety_blocked:
            return T["blocked"]
        if state.awaiting_confirmation == "reset":
            return "Confirma ou cancela primeiro a eliminação do plano."
        if nlu.requires_clarification or re.search(r"\bou\b", text):
            return "Indica um exercício e os dias em que queres adicioná-lo."
        if cardio:
            parsed = fallback_nlu.cardio_request(text)
            if parsed:
                minutes, remaining = parsed
                total = fallback_nlu.duration(remaining)
            elif nlu.slot_updates.cardio_minutes:
                minutes = nlu.slot_updates.cardio_minutes
            elif re.search(r"\d+\s*min", text):
                return "Quantos minutos de cardio queres adicionar?"
            if minutes is not None and not 1 <= minutes <= 180:
                return "Indica entre 1 e 180 minutos de cardio."
            if total is not None and not 15 <= total <= 180:
                return "Indica uma duração total entre 15 e 180 minutos."
            if not days:
                every = True
        else:
            term = exercise_term(text) if explicit else preferred[0]
            timed = re.fullmatch(r"(\d{1,3})\s*(?:minutos?|min) (?:de |na |no )?(.+)", term)
            if timed:
                minutes, term = int(timed[1]), timed[2]
                if not 1 <= minutes <= 180:
                    return "Indica entre 1 e 180 minutos de cardio."
            exact, family = slot_manager.resolve_exercise(term, generator.exercises)
            options = exact or family
            if len(options) != 1:
                examples = ", ".join(generator.by_id[i].name.pt_PT for i in options[:4])
                return ("Qual é o exercício que queres adicionar? "
                        + (f"Encontrei {examples}." if examples else "Indica o nome do catálogo."))
            target = options[0]
            if generator.by_id[target].exercise_type == "cardio" and not days:
                every = True
            if minutes and target not in generator.rules["continuous_cardio"]:
                return "Só posso fixar minutos num exercício de cardio contínuo."
    if state.safety_blocked:
        return T["blocked"]
    if every and days:
        return "Queres adicionar em todas as sessões ou apenas nos dias indicados?"
    if state.awaiting_confirmation and not days and not every:
        return "Confirma ou cancela primeiro a alteração em curso."
    if not days and not every:
        state.addition_target = target
        return f"Em que dia queres adicionar {generator.by_id[target].name.pt_PT}?"
    if every:
        days = [s.day for s in state.plan.sessions]
    original = state.previous_profile or state.profile
    profile = state.profile.model_copy(deep=True)
    if state.previous_profile and any(
            getattr(original, k) != getattr(profile, k)
            for k in type(profile).model_fields if k != "session_duration_minutes"):
        return "Confirma ou cancela primeiro a alteração de perfil em curso."
    if total:
        profile.session_duration_minutes = total
    if every and (not target or generator.by_id[target].exercise_type == "cardio"):
        if minutes:
            profile.cardio_minutes = minutes
        if "cardio" not in profile.training_preferences:
            profile.training_preferences.append("cardio")
    try:
        result, changes = PlanModifier(generator).add(
            state.plan, profile, state.alternatives, days, target, minutes)
    except EditError as exc:
        return f"{exc} O plano mantém-se."
    old = dict(state.plan.week())
    lines, extensions = [], []
    for session, item in changes:
        day = T["days"][session.day]
        name = generator.by_id[item.exercise_id].name.pt_PT
        duration = (session.estimated_duration_seconds + 59) // 60
        if item.duration_seconds and item.sets == 1 and item.duration_seconds % 60 == 0:
            amount = f"{item.duration_seconds // 60} min de cardio"
        else:
            dose = f"{item.duration_seconds} s" if item.duration_seconds else f"{item.reps_min}–{item.reps_max}"
            amount = f"{item.sets} × {dose}"
        lines.append(f"• {day} — {name} ({amount}) · total previsto {duration} min")
        previous = old[session.day]
        if duration > previous.time_limit(profile):
            extensions.append(f"{day} de {previous.time_limit(profile)} para {duration} min")
    if profile.session_duration_minutes != original.session_duration_minutes:
        lines.append(f"Novo limite geral pedido — {profile.session_duration_minutes} min.")
    if extensions:
        lines.append("Para manter todos os exercícios, preciso de prolongar estas sessões — "
                     + ", ".join(extensions) + ".")
    if any(s.extra_slot and not old[s.day].extra_slot for s, _ in changes):
        lines.append("A proposta inclui um lugar adicional nas sessões que já estavam completas.")
    state.active_task = state.pending_slot = state.pending_edit = state.replacement = None
    state.last_question = state.last_answer = state.pending_query = None
    state.previous_profile = original
    state.profile = profile
    state.addition = PlanRevision(plan=result.plan, profile=profile.model_copy(deep=True),
                                  alternatives=result.alternatives, description="\n".join(lines))
    state.awaiting_confirmation = "replace"
    question = ("Confirmas a adição e o prolongamento indicado?" if extensions
                else "Confirmas a adição?")
    return "\n".join(["Posso acrescentar o seguinte sem substituir exercícios nem alterar séries:",
                      *lines, question])
