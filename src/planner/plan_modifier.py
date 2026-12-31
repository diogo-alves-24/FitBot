"""Alterações locais em cópias do plano. Nenhuma operação escreve no estado do diálogo."""
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4

from src.models.exercise import Equipment
from src.models.user_profile import Weekday
from src.planner.constraints import violations
from src.planner.plan_generator import GenerationResult, PlanGenerator
from src.planner.plan_validator import validate_plan
from src.planner.scoring import WeekState, score
from src.planner.volume_manager import exercise_seconds, prescribe, session_seconds, wants_cardio


class EditError(ValueError):
    """Pedido impossível ou incompleto. O plano original continua válido."""


class PlanModifier:
    def __init__(self, generator: PlanGenerator):
        self.generator = generator
        self.by_id = generator.by_id
        self.rules = generator.rules

    @staticmethod
    def _session(plan, day):
        session = next((s for s in plan.sessions if s.day == day), None)
        if session is None:
            raise EditError("Esse dia é de descanso. Escolhe um dia com treino.")
        return session

    def _finish(self, plan, profile, alternatives):
        report = validate_plan(plan, profile, self.by_id, self.rules)
        if not report.is_valid:
            reason = "A alteração não respeita as restrições da semana."
            if any(e.startswith("insufficient_recovery") for e in report.errors):
                reason = "Essa troca não deixa recuperação suficiente entre sessões."
            elif "day_not_available" in report.errors:
                reason = "Esse dia não faz parte da tua disponibilidade."
            raise EditError(reason)
        plan.plan_id = uuid4().hex
        plan.created_at = datetime.now(timezone.utc)
        plan.version += 1
        coverage = self.generator._coverage(plan.sessions)
        plan.split_reasons = [r for r in plan.split_reasons if not r.startswith("cobertura muscular")]
        plan.split_reasons.append(f"cobertura muscular obtida: {coverage:.2f}")
        return GenerationResult(plan, report, {}, alternatives)

    def add(self, plan, profile, alternatives, days, exercise_id=None, minutes=None):
        """Proposta atómica. Nunca reduz séries, desloca dias ou troca exercícios."""
        draft = plan.model_copy(deep=True)
        changed = []
        for day in days:
            session = self._session(draft, day)
            items = session.exercises
            cardio = [p for p in items if self.by_id[p.exercise_id].exercise_type == "cardio"]
            if exercise_id and any(p.exercise_id == exercise_id for p in items):
                continue
            if exercise_id:
                exercise = self.by_id[exercise_id]
                if violations(exercise, profile):
                    raise EditError("O exercício é incompatível com o nível, local, equipamento ou exclusões.")
                if cardio and exercise.exercise_type == "cardio":
                    raise EditError("Já existe cardio nessa sessão. Indica se queres trocar esse bloco.")
            else:
                if cardio:
                    block = cardio[0]
                    if not minutes or (block.sets == 1 and block.duration_seconds == minutes * 60
                                       and block.exercise_id in self.rules["continuous_cardio"]):
                        continue
                    raise EditError("Já há cardio com outra duração. Mantive o bloco existente.")
                options = [e for e in self.generator.exercises if e.exercise_type == "cardio"
                           and not violations(e, profile)
                           and (not minutes or e.id in self.rules["continuous_cardio"])]
                if not options:
                    raise EditError("Não há uma modalidade de cardio compatível com o pedido.")
                exercise = min(options, key=lambda e: (
                    e.id not in profile.preferred_exercises, e.id not in self.rules["continuous_cardio"],
                    e.setup_seconds, e.id))
            item = prescribe(exercise, profile, self.rules)
            if minutes:
                if exercise.id not in self.rules["continuous_cardio"]:
                    raise EditError("Só posso fixar minutos num exercício de cardio contínuo.")
                item.duration_seconds = minutes * 60
            if len(items) >= self.rules["max_exercises_per_session"]:
                if session.extra_slot:
                    raise EditError("A sessão já usou o lugar adicional. Escolhe outra sessão.")
                session.extra_slot = True
            # A ordem relativa de todos os exercícios antigos mantém-se.
            position = items.index(cardio[0]) if cardio else len(items)
            items.insert(position, item)
            seconds = session_seconds(items, self.by_id, self.rules)
            needed = (seconds + 59) // 60
            if needed > 180:
                raise EditError("A sessão ultrapassaria o máximo de 180 minutos.")
            if needed > session.time_limit(profile):
                session.approved_extension_minutes = needed
            session.estimated_duration_seconds = seconds
            changed.append((session, item))
        if not changed:
            raise EditError("Esse exercício já está incluído nas sessões pedidas.")
        return self._finish(draft, profile, deepcopy(alternatives)), changed

    def swap(self, plan, profile, alternatives, first: Weekday, second: Weekday):
        if first == second:
            raise EditError("Escolhe dois dias diferentes.")
        draft = plan.model_copy(deep=True)
        a, b = dict(draft.week())[first], dict(draft.week())[second]
        if not a and not b:
            raise EditError("Os dois dias são de descanso.")
        # A ordem das sessões define o modelo da divisão. A vista semanal usa o dia.
        if a:
            a.day = second
        if b:
            b.day = first
        mapping = {first.value: second.value, second.value: first.value}
        remapped = {}
        for key, values in alternatives.items():
            day, exercise = key.split(":", 1)
            remapped[f"{mapping.get(day, day)}:{exercise}"] = list(values)
        return self._finish(draft, profile, remapped)

    def shorten(self, plan, profile, alternatives, day: Weekday, minutes: int):
        if not 15 <= minutes <= 180:
            raise EditError("Indica um limite entre 15 e 180 minutos.")
        draft = plan.model_copy(deep=True)
        session = self._session(draft, day)
        if minutes >= session.time_limit(profile):
            raise EditError("O limite atual já é igual ou inferior ao solicitado.")
        session.approved_extension_minutes = minutes if minutes > profile.session_duration_minutes else None
        session.duration_limit_minutes = minutes
        items = session.exercises
        others = deepcopy(alternatives)
        while session_seconds(items, self.by_id, self.rules) > minutes * 60:
            # Preservar os exercícios e os descansos antes de retirar acessórios.
            reducible = [p for p in items if p.sets > self.rules["min_sets"]
                         and self.by_id[p.exercise_id].exercise_type != "cardio"]
            if reducible:
                max(reversed(reducible), key=lambda p: p.sets).sets -= 1
                continue
            if len(items) <= self.rules["min_exercises_per_session"]:
                raise EditError("Não consigo cumprir esse tempo mantendo o mínimo da sessão.")
            def priority(p):
                exercise = self.by_id[p.exercise_id]
                essential = any(
                    slot["required"] and exercise.movement_pattern.value in slot["patterns"]
                    and (not slot["muscles"] or exercise.primary_muscle.value in slot["muscles"])
                    for slot in self.rules["session_templates"][session.focus])
                preferred = (p.exercise_id in profile.preferred_exercises or
                             (exercise.exercise_type == "cardio" and
                              "cardio" in profile.training_preferences))
                return (essential, preferred, exercise.mechanics == "compound",
                        p.score.total if p.score else 0)
            removable = [p for p in reversed(items) if not (
                self.by_id[p.exercise_id].exercise_type == "cardio" and wants_cardio(profile, self.by_id))]
            if not removable:
                raise EditError("O cardio pedido não cabe nessa duração.")
            removed = min(removable, key=priority)
            items.remove(removed)
            others.pop(f"{day.value}:{removed.exercise_id}", None)
        session.estimated_duration_seconds = session_seconds(items, self.by_id, self.rules)
        return self._finish(draft, profile, others)

    def candidates(self, plan, profile, session, old, target_ids=None, equipment=None):
        """Ordenar opções da sessão sem modificar o plano."""
        source = self.by_id[old.exercise_id]
        index = session.exercises.index(old)
        used = {p.exercise_id for p in session.exercises}
        week = WeekState()
        for other in plan.sessions:
            for p in other.exercises:
                if p is old:
                    continue
                exercise = self.by_id[p.exercise_id]
                week.uses[exercise.id] += 1
                if exercise.exercise_type != "cardio":
                    week.sets_per_muscle[exercise.primary_muscle] += p.sets
        options = []
        limit = session.time_limit(profile) * 60
        for e in self.generator.exercises:
            if e.id in used or (target_ids is not None and e.id not in target_ids):
                continue
            if (e.primary_muscle != source.primary_muscle
                    or e.movement_pattern != source.movement_pattern):
                continue
            if violations(e, profile):
                continue
            if profile.cardio_minutes and source.exercise_type == "cardio" and e.id not in self.rules["continuous_cardio"]:
                continue
            if equipment and not any(equipment in option and set(option) <= profile.effective_equipment()
                                     for option in e.equipment_options):
                continue
            candidate = prescribe(e, profile, self.rules, sets=old.sets)
            trial = list(session.exercises)
            trial[index] = candidate
            seconds = session_seconds(trial, self.by_id, self.rules)
            if seconds <= limit:
                options.append((e, candidate, exercise_seconds(candidate, e), seconds))
        if not options:
            return []
        fastest = min(option[2] for option in options)
        for e, candidate, seconds, _ in options:
            candidate.score = score(e, profile, week, self.rules, self.generator.weights, seconds, fastest)
        options.sort(key=lambda o: (-o[1].score.total, o[0].id))
        return options

    def _substitute(self, plan, profile, alternatives, session, old, target_ids, equipment):
        source = self.by_id[old.exercise_id]
        index = session.exercises.index(old)
        options = self.candidates(plan, profile, session, old, target_ids, equipment)
        if not options:
            raise EditError("Não encontrei uma alternativa compatível para " + source.name.pt_PT + ".")
        exercise, replacement, _, duration = options[0]
        session.exercises[index] = replacement
        session.estimated_duration_seconds = duration
        alternatives.pop(f"{session.day.value}:{source.id}", None)
        for key in list(alternatives):
            if key.startswith(session.day.value + ":"):
                alternatives[key] = [(i, s) for i, s in alternatives[key] if i != exercise.id]
        alternatives[f"{session.day.value}:{exercise.id}"] = [
            (e.id, p.score.total) for e, p, _, _ in options[1:4]]
        return replacement

    def replace(self, plan, profile, alternatives, day: Weekday, exercise_id: str,
                target_ids: set[str] | None = None, equipment: Equipment | None = None):
        draft = plan.model_copy(deep=True)
        session = self._session(draft, day)
        old = next((p for p in session.exercises if p.exercise_id == exercise_id), None)
        if old is None:
            raise EditError("Esse exercício não está na sessão indicada.")
        others = deepcopy(alternatives)
        self._substitute(draft, profile, others, session, old, target_ids, equipment)
        return self._finish(draft, profile, others)

    def apply_exclusions(self, plan, profile, alternatives):
        """Reparar apenas as ocorrências proibidas, ou rejeitar a proposta inteira."""
        draft = plan.model_copy(deep=True)
        others = deepcopy(alternatives)
        for session in draft.sessions:
            for item in list(session.exercises):
                if item.exercise_id in profile.excluded_exercises:
                    self._substitute(draft, profile, others, session, item, None, None)
        for key, candidates in others.items():
            others[key] = [(i, s) for i, s in candidates if i not in profile.excluded_exercises]
        return self._finish(draft, profile, others)
