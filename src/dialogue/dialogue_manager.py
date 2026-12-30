"""Ciclo NLU -> DST -> Policy -> NLG. Todo o estado está em ConversationState."""
import json
import re

from src.dialogue import fallback_nlu, hybrid_nlu, safety, slot_manager
from src.dialogue.response_generator import T, plan_text, session_text, warnings_text
from src.llm.base_provider import LLMError, LLMProvider
from src.llm.prompts import QUESTION_SYSTEM
from src.llm.structured_output import extract
from src.models.conversation import (EDITABLE_SLOTS, ConversationState, Intent, Message,
                                     NLUResult)
from src.planner.constraints import violations
from src.planner.plan_generator import InfeasiblePlanError, PlanGenerator
from src.services.exercise_service import normalize

MAX_HISTORY = 50
PLAN_SLOTS = {"training_goal", "experience_level", "sessions_per_week", "available_days",
              "session_duration_minutes", "training_location", "available_equipment",
              "preferred_exercises", "excluded_exercises", "priority_muscle_groups",
              "preferred_split", "training_preferences"}


class DialogueManager:
    def __init__(self, provider: LLMProvider, generator: PlanGenerator | None = None):
        self.provider = provider
        self.generator = generator or PlanGenerator()
        self.nlu_source: str | None = None  # "llm" ou "regras", na última mensagem
        self.nlu_error: str | None = None
        self.last_nlu: NLUResult | None = None  # para depuração

    def handle(self, state: ConversationState, message: str) -> str:
        message = message.strip()[:1000]
        self.nlu_source = self.nlu_error = self.last_nlu = None
        reply = self._reply(state, message)
        state.history += [Message(role="user", content=message),
                          Message(role="assistant", content=reply)]
        del state.history[:-MAX_HISTORY]
        return reply

    # --- NLU ---------------------------------------------------------------
    def _understand(self, state, message) -> NLUResult:
        # Referências explícitas evitam reenviar o texto do plano e extrair dados antigos.
        context = json.dumps({
            "profile": state.profile.model_dump(exclude={"user_id", "name", "current_plan_id"}),
            "pending_slot": state.pending_slot, "task": state.active_task,
            "confirmation": state.awaiting_confirmation, "clarify": state.clarifications,
            "choices": state.choices, "pending_query": state.pending_query, "last_day": state.last_day,
            "last_exercise": state.last_exercise, "has_plan": state.plan is not None,
        }, ensure_ascii=False)
        try:
            result = extract(self.provider, [{"role": "user", "content": message}], context)
            merged = hybrid_nlu.combine(message, result, state.pending_slot)
            self.nlu_source = "llm" if merged == result else "híbrido"
            return merged
        except LLMError as exc:
            self.nlu_source, self.nlu_error = "regras", str(exc)
            return fallback_nlu.interpret(message, state.pending_slot)

    @staticmethod
    def _ambiguities(state, nlu):
        if not nlu.requires_clarification:
            return []
        supplied = nlu.slot_updates.changes()
        missing = state.profile.missing_fields() if state.active_task else []
        # Um campo obrigatório em falta já terá uma pergunta própria.
        return [f for f in nlu.ambiguous_fields if f in EDITABLE_SLOTS
                and (f in supplied or f not in missing or f == state.pending_slot)]

    @staticmethod
    def _yes_or_no(message: str) -> Intent | None:
        """Só respostas inequívocas; o resto é interpretado pelo NLU."""
        text = " ".join(normalize(message).replace(",", " ").strip(" .!").split())
        if re.fullmatch(r"(sim|quero|claro|ok|pode ser|podes|confirmo|avanca)"
                        r"( quero| podes| por favor| substitui)?", text):
            return Intent.CONFIRM
        if re.fullmatch(r"nao( quero| obrigad[oa])?", text):
            return Intent.DENY
        return None

    def _reference(self, state, message):
        text = normalize(message).strip(" .?!")
        if state.choices and state.pending_slot:
            option = re.fullmatch(r"(?:a )?(primeira|segunda)(?: opcao)?", text)
            if option:
                value = state.choices[int(option[1] == "segunda")]
                return NLUResult(intents=["provide_information"],
                                 slot_updates={state.pending_slot: value})
        if state.pending_query == "day" or (state.last_day and not state.pending_slot):
            day = re.fullmatch(r"(?:e )?(?:na |no )?(\w+)(?: feira)?", text)
            if day and day[1] in fallback_nlu.DAYS:
                return NLUResult(intents=["show_day"], target_day=fallback_nlu.DAYS[day[1]])
            if text in ("esse dia", "mostra esse dia", "repete esse dia") and state.last_day:
                return NLUResult(intents=["show_day"], target_day=state.last_day)
        if state.pending_query == "exercise" and any(
                slot_manager.resolve_exercise(text, self.generator.exercises)):
            return NLUResult(intents=["explain_exercise"], target_exercise=text)
        if state.last_exercise and text in ("esse exercicio", "explica esse exercicio"):
            return NLUResult(intents=["explain_exercise"], target_exercise=state.last_exercise)

    @staticmethod
    def _finish(state):
        state.active_task = state.pending_slot = state.awaiting_confirmation = None
        state.pending_query = None
        state.clarifications.clear()
        state.choices.clear()

    # --- Policy --------------------------------------------------------------
    def _reply(self, state, message) -> str:
        flag = safety.check(message)
        if flag in ("health", "minor"):
            self._restore_profile(state)
            self._finish(state)
            state.safety_blocked = True
            return T[flag]
        if flag:
            return self._resume(state, T[flag])

        answer = self._yes_or_no(message) if state.awaiting_confirmation else None
        if answer:
            nlu = NLUResult(intents=[answer])
        else:
            nlu = self._reference(state, message) or self._understand(state, message)
        options = fallback_nlu.choices(message, state.pending_slot)
        if options and (Intent.CREATE_PLAN in nlu.intents or nlu.slot_updates.changes()
                        or Intent.PROVIDE_INFORMATION in nlu.intents):
            nlu.requires_clarification = True
            nlu.ambiguous_fields = list(dict.fromkeys(nlu.ambiguous_fields + list(options)))
        self.last_nlu = nlu
        intents = set(nlu.intents)
        if Intent.CANCEL in intents:
            self._restore_profile(state)
            self._finish(state)
            return T["cancelled"]
        if state.awaiting_confirmation and Intent.DENY in intents:
            self._restore_profile(state)
            self._finish(state)
            return T["kept"]
        # Uma confirmação também pode conter uma nova alteração. Só um sim
        # inequívoco executa a operação pendente, mesmo que o modelo diga confirm.
        if answer == Intent.CONFIRM:
            action = state.awaiting_confirmation
            state.awaiting_confirmation = None
            if action == "reset":
                self._restore_profile(state)
                self._finish(state)
                state.plan, state.alternatives = None, {}
                state.profile.current_plan_id = None
                state.last_day = state.last_exercise = None
                return T["deleted"]
            return self._generate(state)
        if Intent.RESET_PLAN in intents:
            if not state.plan:
                return T["no_plan"]
            self._restore_profile(state)
            self._finish(state)
            state.awaiting_confirmation = "reset"
            return T["confirm_reset"]

        if state.safety_blocked and (
            nlu.requires_clarification or Intent.CREATE_PLAN in intents
            or nlu.slot_updates.changes() or nlu.slot_removals or nlu.list_removals
        ):
            return T["blocked"]
        if Intent.CREATE_PLAN in intents:
            state.active_task = Intent.CREATE_PLAN
        fields = self._ambiguities(state, nlu)
        if nlu.requires_clarification:
            fields.extend(f for f in options if f not in fields)
        before = state.profile
        state.profile, problems = slot_manager.apply(before, nlu, self.generator.exercises)
        changed = {f for f in PLAN_SLOTS
                   if getattr(before, f) != getattr(state.profile, f)}
        if state.plan and changed and state.previous_profile is None:
            state.previous_profile = before
        parts = []
        if problems:
            parts.append(T["problem"].format(items=", ".join(problems)))
        if before.preferred_language != state.profile.preferred_language \
                and state.profile.preferred_language != "pt-PT":
            parts.append(T["language"])
        resolved = set(nlu.slot_updates.changes()) - set(problems) - set(fields)
        state.clarifications = list(dict.fromkeys(
            [f for f in state.clarifications if f not in resolved] + fields))
        if state.pending_slot in resolved:
            state.choices.clear()
        if fields:
            state.choices = options.get(state.clarifications[0], [])
        if changed or fields or Intent.CREATE_PLAN in intents:
            state.awaiting_confirmation = None
            state.active_task = Intent.CREATE_PLAN
        if fields:
            return self._resume(state, "\n".join(parts))

        for intent, key in ((Intent.GREET, "greet"), (Intent.HELP, "help"),
                            (Intent.GOODBYE, "goodbye"), (Intent.OUT_OF_SCOPE, "out_of_scope")):
            if intent in intents:
                parts.append(T[key])
        if intents & {Intent.ASK_TRAINING_QUESTION, Intent.ASK_MUSCLE_GROUP}:
            parts.append(self._answer(message))
        if Intent.EXPLAIN_PLAN in intents:
            parts.append(self._explain_plan(state))
        if Intent.EXPLAIN_EXERCISE in intents:
            reply = self._explain_exercise(state, nlu.target_exercise)
            if state.plan:
                state.pending_query = "exercise" if reply == T["which_exercise"] else None
                if not state.pending_query:
                    state.last_exercise = nlu.target_exercise
            parts.append(reply)
        if Intent.SHOW_PLAN in intents:
            parts.append(plan_text(state.plan, self.generator.by_id) if state.plan else T["no_plan"])
        if Intent.SHOW_DAY in intents:
            if state.plan:
                state.pending_query = None if nlu.target_day else "day"
                if nlu.target_day:
                    state.last_day = nlu.target_day
            parts.append(self._show_day(state, nlu.target_day))
        if intents & {Intent.EXPORT_PLAN, Intent.REPLACE_EXERCISE}:
            parts.append(T["not_yet"])

        if problems and state.awaiting_confirmation:
            self._restore_profile(state)
            self._finish(state)
            return "\n".join(parts + [T["kept"]])
        if state.active_task and not state.clarifications and not state.awaiting_confirmation:
            if not state.profile.missing_fields():
                if not state.plan:
                    return "\n".join(parts + [self._generate(state)])
                state.pending_slot = None
                state.awaiting_confirmation = "replace"
            elif changed and not parts:
                parts.append(T["noted"])
        return self._resume(state, "\n".join(parts))

    def _resume(self, state, text: str) -> str:
        """Depois de uma digressão, volta à pergunta ou confirmação pendente."""
        if state.clarifications:
            state.pending_slot = state.clarifications[0]
            names = ", ".join(T["fields"].get(f, f) for f in state.clarifications)
            question = T["clarify"].format(fields=names)
            if state.choices:
                question += f" {state.choices[0]} ou {state.choices[1]}?"
        elif state.awaiting_confirmation:
            question = T[f"confirm_{state.awaiting_confirmation}"]
        elif state.active_task == Intent.CREATE_PLAN and state.profile.missing_fields():
            state.pending_slot = state.profile.missing_fields()[0]
            question = T["ask"][state.pending_slot]
        else:
            state.pending_slot, question = None, ""
        return "\n".join(p for p in (text, question) if p) or T["fallback"]

    # --- Ações -------------------------------------------------------------
    @staticmethod
    def _restore_profile(state):
        """Alteração recusada ou falhada: o perfil volta a corresponder ao plano."""
        if state.previous_profile:
            state.profile, state.previous_profile = state.previous_profile, None

    def _generate(self, state) -> str:
        if state.safety_blocked:
            return T["blocked"]
        if state.profile.missing_fields() or state.clarifications:
            state.active_task = Intent.CREATE_PLAN
            return self._resume(state, "")
        self._finish(state)
        try:
            result = self.generator.generate(state.profile)
        except InfeasiblePlanError as exc:  # o plano anterior não é tocado
            self._restore_profile(state)
            return T["infeasible"].format(reason=str(exc))
        state.plan, state.alternatives, state.active_task = result.plan, result.alternatives, None
        state.previous_profile = None
        state.last_day = state.last_exercise = None
        state.profile.current_plan_id = result.plan.plan_id
        parts = [T["created"], plan_text(result.plan, self.generator.by_id),
                 warnings_text(result.report.warnings)]
        return "\n".join(p for p in parts if p)

    def _answer(self, message) -> str:
        try:
            return self.provider.complete(QUESTION_SYSTEM,
                                          [{"role": "user", "content": message}]).strip()
        except LLMError:
            text = normalize(message)
            return next((v for k, v in T["glossary"].items() if k in text), T["no_answer"])

    def _show_day(self, state, day) -> str:
        if not state.plan:
            return T["no_plan"]
        if day is None:
            return T["which_day"]
        return session_text(day, dict(state.plan.week())[day], self.generator.by_id)

    def _explain_plan(self, state) -> str:
        if not state.plan:
            return T["no_plan"]
        return T["explain_plan"].format(split=T["splits"][state.plan.split.value],
                                        reasons="; ".join(state.plan.split_reasons))

    def _explain_exercise(self, state, term) -> str:
        if not state.plan:
            return T["no_plan"]
        exact, family = slot_manager.resolve_exercise(term or "", self.generator.exercises)
        matches = set(exact or family)
        if not matches:
            return T["which_exercise"]
        by_id = self.generator.by_id
        for session in state.plan.sessions:
            for planned in session.exercises:
                if planned.exercise_id in matches:
                    parts = planned.score.components
                    weights = self.generator.weights
                    top = sorted(parts, key=lambda k: -parts[k] * weights[k])[:3]
                    others = state.alternatives.get(f"{session.day.value}:{planned.exercise_id}", [])
                    return T["explain_exercise"].format(
                        name=by_id[planned.exercise_id].name.pt_PT,
                        score=f"{planned.score.total:.2f}",
                        criteria=", ".join(T["components"][k] for k in top),
                        alternatives=", ".join(by_id[i].name.pt_PT for i, _ in others) or "nenhuma")
        exercise = by_id[sorted(matches)[0]]
        reasons = violations(exercise, state.profile) or ["not_selected"]
        return T["not_in_plan"].format(
            name=exercise.name.pt_PT,
            reason="Motivo: " + ", ".join(T["reasons"][r] for r in reasons) + ".")
