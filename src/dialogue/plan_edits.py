"""Pedidos locais em pt-PT e histórico de versões por conversa, sem armazenamento externo."""
import re
from copy import deepcopy
from datetime import date

from src.dialogue.operations import EDITS, REGIONS, days_in
from src.dialogue.response_generator import MUSCLES, T, plan_text, session_text, warnings_text
from src.dialogue.slot_manager import resolve_exercise
from src.models.conversation import Intent as I, PlanRevision, ReplacementContext
from src.planner.constraints import violations
from src.planner.plan_modifier import EditError, PlanModifier
from src.planner.plan_validator import validate_plan
from src.services.exercise_service import normalize


def commit(state, result, description):
    """Só recebe propostas já validadas. Guardar o perfil anterior à confirmação."""
    if state.safety_blocked or not result.report.is_valid:
        raise EditError("A alteração não foi validada.")
    if state.plan:
        state.revisions.append(PlanRevision(
            plan=state.plan.model_copy(deep=True),
            profile=(state.previous_profile or state.profile).model_copy(deep=True),
            alternatives=deepcopy(state.alternatives), description=state.version_description))
    state.version_counter = max(state.version_counter, state.plan.version if state.plan else 0) + 1
    result.plan.version = state.version_counter
    state.plan, state.alternatives = result.plan, result.alternatives
    state.profile.current_plan_id = result.plan.plan_id
    state.version_description = description
    state.previous_profile = state.last_day = state.last_exercise = None
    state.pending_edit = state.pending_query = None
    state.replacement = None


def _undo(state, generator):
    if not state.revisions:
        return "Não há alterações anteriores para desfazer."
    previous = state.revisions[-1]
    report = validate_plan(previous.plan, previous.profile, generator.by_id, generator.rules)
    if not report.is_valid:
        raise EditError("A versão anterior já não é válida.")
    state.revisions.pop()
    state.plan, state.profile = previous.plan, previous.profile
    state.alternatives = previous.alternatives
    state.version_description = previous.description
    state.previous_profile = state.last_day = state.last_exercise = None
    state.pending_edit = state.pending_query = None
    state.replacement = None
    return f"Recuperei a versão {state.plan.version}. {state.version_description}"


def _versions(state):
    lines = [f"Versão {rev.plan.version} — {rev.description}" for rev in state.revisions]
    lines.append(f"Versão {state.plan.version} (atual) — {state.version_description}")
    return "\n".join(lines)


def _ids(term, generator):
    name = re.sub(r"^(?:o|a|os|as|um|uma) ", "", normalize(term or "").strip(" .?!"))
    exact, family = resolve_exercise(name, generator.exercises)
    return exact, family


def _occurrence(state, request, generator, answer):
    context = state.replacement
    term = request.target_exercise
    day = request.target_day
    if not term or normalize(term) in {"esse exercicio", "este exercicio", "isso", "outro", "esse"}:
        if context:
            term, day = context.exercise_id, day or context.day
        else:
            term = state.last_exercise
    if not term:
        raise EditError("Indica o exercício que queres trocar.")
    exact, family = _ids(term, generator)
    candidates = exact if exact and len(normalize(term).split()) > 1 else (family or exact)
    matches = [(d, p.exercise_id) for d, session in state.plan.week() if session
               and (not day or d == day) for p in session.exercises if p.exercise_id in candidates]
    if not matches:
        state.replacement = None
        raise EditError("Não encontrei esse exercício no plano para o dia indicado.")
    if len(matches) > 1 and answer:
        if answer.isdecimal() and 1 <= int(answer) <= len(matches):
            matches = [matches[int(answer) - 1]]
        elif len(days_in(answer)) == 1:
            narrowed = [pair for pair in matches if pair[0] == days_in(answer)[0]]
            if len(narrowed) == 1:
                matches = narrowed
    if len(matches) > 1:
        state.pending_edit = request
        state.replacement = None
        names = [f"{i}. {T['days'][d]} — {generator.by_id[eid].name.pt_PT}"
                 for i, (d, eid) in enumerate(matches, 1)]
        return "Qual queres substituir? Responde com o número ou o dia.\n" + "\n".join(names)
    day, source = matches[0]
    if not context or (context.day, context.exercise_id) != (day, source):
        state.replacement = ReplacementContext(day=day, exercise_id=source)
    return state.replacement


def _reason(generator, profile, source, target, session):
    e = generator.by_id[target]
    reasons = []
    if any(p.exercise_id == target for p in session.exercises):
        reasons.append("já faz parte desta sessão")
    if e.primary_muscle != source.primary_muscle:
        reasons.append("trabalha outro músculo principal")
    if e.movement_pattern != source.movement_pattern:
        reasons.append("tem um padrão de movimento diferente")
    reasons.extend(T["reasons"][key] for key in violations(e, profile))
    return e.name.pt_PT + " — " + ", ".join(reasons or ["não cabe no tempo disponível"]) + "."


def _exercise_request(state, request, generator, answer):
    context = _occurrence(state, request, generator, answer)
    if isinstance(context, str):
        return context
    day, source_id = context.day, context.exercise_id
    before = dict(state.plan.week())[day]
    old = next(p for p in before.exercises if p.exercise_id == source_id)
    source = generator.by_id[source_id]
    modifier = PlanModifier(generator)
    options = modifier.candidates(state.plan, state.profile, before, old)
    allowed = {e.id for e, *_ in options}
    target_ids = None
    reason = ""
    if request.replacement_exercise:
        exact, family = _ids(request.replacement_exercise, generator)
        target_ids = set(exact or family)
        if not target_ids:
            reason = "Não reconheci o exercício pedido."
        elif not target_ids & allowed:
            context.rejected = sorted(set(context.rejected) | target_ids)
            reason = _reason(generator, state.profile, source, sorted(target_ids)[0], before)
    if request.replacement_equipment:
        eligible = {e.id for e, *_ in options if any(
            request.replacement_equipment in group and set(group) <= state.profile.effective_equipment()
            for group in e.equipment_options)}
        target_ids = eligible if target_ids is None else target_ids & eligible
        if not target_ids:
            reason = "Não há substituto compatível com esse equipamento."
    if target_ids is None:
        target_ids = allowed - set(context.rejected)
    if not target_ids and not reason:
        reason = "Não há substituto compatível com as restrições da sessão."
    if reason or I.SUGGEST_ALTERNATIVES in request.intents:
        pool = allowed if reason else target_ids
        context.suggestions = [e.id for e, *_ in options
                               if e.id in pool and e.id not in context.rejected][:3]
        lines = [reason, f"Mantive {source.name.pt_PT} em {T['days'][day]}."]
        if context.suggestions:
            lines.append("Alternativas disponíveis. Podes responder com o número.")
            lines.extend(f"{i}. {generator.by_id[eid].name.pt_PT}"
                         for i, eid in enumerate(context.suggestions, 1))
        return "\n".join(filter(None, lines))
    result = modifier.replace(state.plan, state.profile, state.alternatives, day, source_id,
                              target_ids, request.replacement_equipment)
    index = before.exercises.index(old)
    new_id = dict(result.plan.week())[day].exercises[index].exercise_id
    description = (f"{T['days'][day]} — substituí {source.name.pt_PT} "
                   f"por {generator.by_id[new_id].name.pt_PT}.")
    commit(state, result, description)
    state.last_exercise = new_id
    return _summary(state, result, generator, [day])


def _summary(state, result, generator, days):
    week = dict(result.plan.week())
    lines = [f"Versão {result.plan.version}. {state.version_description}"]
    lines.extend(session_text(day, week[day], generator.by_id) for day in days)
    lines.append(warnings_text(result.report.warnings))
    return "\n".join(line for line in lines if line)


def _profile(profile):
    fields = profile.model_dump(mode="json", exclude={"user_id", "current_plan_id", "preferred_language"})
    labels = {"name": "Nome", "preferred_split": "Divisão", "training_preferences": "Preferências",
              "priority_muscle_groups": "Grupos prioritários"}
    values = {"hypertrophy": "hipertrofia", "strength": "força", "weight_loss": "perda de peso",
              "general_fitness": "condição física", "muscular_endurance": "resistência muscular",
              "full_gym": "ginásio", "home_equipment": "casa com equipamento",
              "home_no_equipment": "casa sem equipamento", "outdoor": "exterior",
              "beginner": "iniciante", "intermediate": "intermédio", "advanced": "avançado",
              "free_weights": "pesos livres", "bodyweight": "peso corporal", "machines": "máquinas",
              "compound": "compostos", "isolation": "isolamento", **MUSCLES, **T["days"], **T["splits"]}
    lines = []
    for key, value in fields.items():
        if value:
            items = value if isinstance(value, list) else [value]
            label = T["fields"].get(key, labels.get(key, key))
            lines.append(label.capitalize() + " — " + ", ".join(
                str(values.get(v, v)).replace("_", " ") for v in items))
    return "\n".join(lines) or "Ainda não tenho dados do teu perfil."


def _consult(state, request, generator):
    intents = set(request.intents)
    if I.SHOW_PROFILE in intents:
        return _profile(state.profile)
    if I.EXERCISE_TECHNIQUE in intents:
        term = request.target_exercise or state.last_exercise
        state.last_lookup = "technique"
        exact, family = _ids(term, generator)
        # Só em consultas. Uma aproximação nunca autoriza uma troca de exercício.
        if term and not (exact or family):
            corrected = re.sub(r"([a-z])\1{2,}", r"\1\1", normalize(term))
            exact, family = _ids(corrected, generator)
        if len(exact or family) != 1:
            state.pending_query = "technique"
            names = [generator.by_id[i].name.pt_PT for i in family[:4]]
            hint = " Por exemplo, " + ", ".join(names) + "." if names else ""
            return "Qual é o nome completo do exercício?" + hint
        state.pending_query = None
        e = generator.by_id[(exact or family)[0]]
        state.last_exercise = e.id
        return f"{e.name.pt_PT} — {e.instructions_pt}\nErros comuns: " + " ".join(e.common_mistakes_pt)
    if I.LIST_EXERCISES in intents:
        state.last_lookup = "catalog"
        groups = REGIONS.get(request.target_muscle, {request.target_muscle})
        names = [e.name.pt_PT for e in generator.exercises
                 if not request.target_muscle or e.primary_muscle in groups]
        return f"Catálogo ({len(names)}) — " + ", ".join(sorted(names))
    if not state.plan:
        return T["no_plan"]
    if I.SHOW_HISTORY in intents:
        return _versions(state)
    if I.SHOW_NEXT_SESSION in intents:
        week = state.plan.week()
        start = date.today().weekday() + 1
        day, session = next((d, s) for d, s in week[start:] + week[:start] if s)
        state.last_day = day
        return session_text(day, session, generator.by_id)
    plans = [revision.plan for revision in state.revisions] + [state.plan]
    if request.target_version:
        selected = next((p for p in plans if p.version == request.target_version), None)
    else:
        selected = plans[-2] if len(plans) > 1 else None
    if not selected:
        return "Não encontrei essa versão nesta conversa."
    if I.SHOW_VERSION in intents:
        return f"Versão {selected.version}\n" + plan_text(selected, generator.by_id)
    lines = [f"Versão {selected.version} → {state.plan.version}"]
    for (day, old), (_, new) in zip(selected.week(), state.plan.week()):
        if old != new:
            lines.append("Antes — " + session_text(day, old, generator.by_id))
            lines.append("Agora — " + session_text(day, new, generator.by_id))
    return "\n".join(lines) if len(lines) > 1 else "As sessões são iguais."


def handle_edit(state, request, message, generator):
    intents = set(request.intents)
    answer = normalize(message).strip(" .!?") if state.pending_edit else None
    if I.LIST_EXERCISES not in intents:
        state.pending_edit = None
    if state.safety_blocked and intents & (EDITS | {I.SUGGEST_ALTERNATIVES, I.EXERCISE_TECHNIQUE}):
        return T["blocked"]
    if not intents & (EDITS | {I.SUGGEST_ALTERNATIVES}):
        return _consult(state, request, generator)
    if not state.plan:
        return T["no_plan"]
    modifier = PlanModifier(generator)
    try:
        if I.UNDO_CHANGE in intents:
            return _undo(state, generator)
        if intents & {I.REPLACE_EXERCISE, I.SUGGEST_ALTERNATIVES}:
            return _exercise_request(state, request, generator, answer)
        day = request.target_day
        if I.SWAP_SESSIONS in intents:
            if not day or not request.second_day:
                raise EditError("Indica os dois dias que queres trocar.")
            days = [day, request.second_day]
            result = modifier.swap(state.plan, state.profile, state.alternatives, *days)
            description = f"Troquei {T['days'][day]} com {T['days'][request.second_day]}."
        else:
            minutes = request.target_minutes
            if not day or not minutes:
                raise EditError("Indica um dia e um limite de tempo em minutos.")
            days = [day]
            result = modifier.shorten(state.plan, state.profile, state.alternatives, day, minutes)
            description = f"Limitei {T['days'][day]} a {minutes} minutos."
        commit(state, result, description)
        return _summary(state, result, generator, days)
    except EditError as error:
        return f"{error} Mantive o plano atual."
