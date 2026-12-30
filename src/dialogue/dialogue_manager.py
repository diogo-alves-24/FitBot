"""Ciclo NLU -> DST -> Policy -> NLG. Todo o estado está em ConversationState."""
from src.dialogue import fallback_nlu, safety, slot_manager
from src.dialogue.response_generator import T, plan_text, session_text, warnings_text
from src.llm.base_provider import LLMError, LLMProvider
from src.llm.prompts import QUESTION_SYSTEM
from src.llm.structured_output import extract
from src.models.conversation import (EDITABLE_SLOTS, ConversationState, Intent, Message,
                                     NLUResult)
from src.planner.constraints import violations
from src.planner.plan_generator import InfeasiblePlanError, PlanGenerator
from src.services.exercise_service import normalize

RECENT_MESSAGES = 6
MAX_HISTORY = 50
PLAN_SLOTS = {"training_goal", "experience_level", "sessions_per_week", "available_days",
              "session_duration_minutes", "training_location", "available_equipment",
              "preferred_exercises", "excluded_exercises", "priority_muscle_groups",
              "preferred_split"}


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
        recent = [m.model_dump() for m in state.history[-RECENT_MESSAGES:]]
        context = (state.profile.model_dump_json(exclude={"user_id", "name", "current_plan_id"})
                   + f" pergunta pendente: {state.pending_slot}")
        try:
            result = extract(self.provider, recent + [{"role": "user", "content": message}], context)
            self.nlu_source = "llm"
            return result
        except LLMError as exc:
            self.nlu_source, self.nlu_error = "regras", str(exc)
            return fallback_nlu.interpret(message, state.pending_slot)

    @staticmethod
    def _ambiguities(state, nlu) -> list[str]:
        """Informação em falta não é ambiguidade: essa é pedida pela recolha normal.
        Os modelos pequenos confundem as duas, por isso não se confia só no indicador."""
        if not nlu.requires_clarification or Intent.CREATE_PLAN in nlu.intents:
            return []
        collecting = state.active_task == Intent.CREATE_PLAN
        missing = state.profile.missing_fields() if collecting else []
        return [f for f in nlu.ambiguous_fields if f in EDITABLE_SLOTS and f not in missing]

    # --- Policy --------------------------------------------------------------
    def _reply(self, state, message) -> str:
        flag = safety.check(message)
        if flag in ("health", "minor"):
            state.safety_blocked, state.active_task = True, None
            state.pending_slot = state.awaiting_confirmation = None
            return T[flag]
        if flag:
            return self._resume(state, T[flag])

        nlu = self.last_nlu = self._understand(state, message)
        intents = set(nlu.intents)
        if Intent.CANCEL in intents:
            self._restore_profile(state)
            state.active_task = state.pending_slot = state.awaiting_confirmation = None
            return T["cancelled"]

        if state.awaiting_confirmation and intents & {Intent.CONFIRM, Intent.DENY}:
            action, state.awaiting_confirmation = state.awaiting_confirmation, None
            if Intent.DENY in intents:
                self._restore_profile(state)
                state.active_task = None
                return T["kept"]
            if action == "reset":
                state.plan, state.alternatives, state.active_task = None, {}, None
                return T["deleted"]
            return self._generate(state)

        before = state.profile
        state.profile, problems = slot_manager.apply(before, nlu, self.generator.exercises)
        if state.plan and state.previous_profile is None and before != state.profile:
            state.previous_profile = before
        changed = {f for f in PLAN_SLOTS
                   if getattr(before, f) != getattr(state.profile, f)}
        parts = []
        if problems:
            parts.append(T["problem"].format(items=", ".join(problems)))
        if before.preferred_language != state.profile.preferred_language \
                and state.profile.preferred_language != "pt-PT":
            parts.append(T["language"])
        if fields := self._ambiguities(state, nlu):
            names = ", ".join(T["fields"].get(f, f) for f in fields)
            return "\n".join(parts + [T["clarify"].format(fields=names)])

        for intent, key in ((Intent.GREET, "greet"), (Intent.HELP, "help"),
                            (Intent.GOODBYE, "goodbye"), (Intent.OUT_OF_SCOPE, "out_of_scope")):
            if intent in intents:
                parts.append(T[key])
        if intents & {Intent.ASK_TRAINING_QUESTION, Intent.ASK_MUSCLE_GROUP}:
            parts.append(self._answer(message))
        if Intent.EXPLAIN_PLAN in intents:
            parts.append(self._explain_plan(state))
        if Intent.EXPLAIN_EXERCISE in intents:
            parts.append(self._explain_exercise(state, nlu.target_exercise))
        if Intent.SHOW_PLAN in intents:
            parts.append(plan_text(state.plan, self.generator.by_id) if state.plan else T["no_plan"])
        if Intent.SHOW_DAY in intents:
            parts.append(self._show_day(state, nlu.target_day))
        if intents & {Intent.EXPORT_PLAN, Intent.REPLACE_EXERCISE}:
            parts.append(T["not_yet"])
        if Intent.RESET_PLAN in intents:
            if not state.plan:
                return T["no_plan"]
            state.awaiting_confirmation = "reset"
            return T["confirm_reset"]

        if Intent.CREATE_PLAN in intents:
            if state.safety_blocked:
                return T["blocked"]
            state.active_task = Intent.CREATE_PLAN

        if state.plan and (changed or (Intent.CREATE_PLAN in intents)):
            if state.safety_blocked:
                return T["blocked"]
            missing = state.profile.missing_fields()
            if missing:
                state.active_task = Intent.CREATE_PLAN
            else:
                state.awaiting_confirmation = "replace"
                return "\n".join(parts + [T["confirm_replace"]])

        if state.active_task == Intent.CREATE_PLAN and not state.awaiting_confirmation:
            if not state.profile.missing_fields():
                return "\n".join(parts + [self._generate(state)])
            if changed and not parts:
                parts.append(T["noted"])
        elif changed:
            # Deu informação sem pedir um plano: começa a recolha.
            state.active_task = Intent.CREATE_PLAN
            if not state.profile.missing_fields():
                return "\n".join(parts + [self._generate(state)])

        return self._resume(state, "\n".join(parts))

    def _resume(self, state, text: str) -> str:
        """Depois de uma digressão, volta à pergunta ou confirmação pendente."""
        if state.awaiting_confirmation:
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
        state.pending_slot = None
        try:
            result = self.generator.generate(state.profile)
        except InfeasiblePlanError as exc:  # o plano anterior não é tocado
            self._restore_profile(state)
            return T["infeasible"].format(reason=str(exc))
        state.plan, state.alternatives, state.active_task = result.plan, result.alternatives, None
        state.previous_profile = None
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
