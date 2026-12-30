"""Geração determinística de planos: heurística gulosa com reparação limitada."""
import hashlib
from dataclasses import dataclass

from src.models.exercise import Exercise
from src.models.user_profile import UserProfile
from src.models.workout import WorkoutPlan, WorkoutSession
from src.planner.constraints import trains_recovering_muscle, violations
from src.planner.plan_validator import ValidationReport, validate_plan
from src.planner.rules import load_rules, load_weights, validate_weights
from src.planner.scoring import WeekState, score
from src.planner.split_selector import adjacent, choose_days, rank_splits
from src.planner.volume_manager import exercise_seconds, prescribe, session_seconds
from src.services.exercise_service import load_exercises


class IncompleteProfileError(ValueError):
    def __init__(self, missing):
        self.missing = missing
        super().__init__(f"perfil incompleto: {missing}")


class InfeasiblePlanError(ValueError):
    """`proven=True`: não existe solução. False: a heurística não a encontrou."""

    def __init__(self, message: str, proven: bool, details: list[str] | None = None):
        self.proven, self.details = proven, details or []
        super().__init__(message)


@dataclass
class GenerationResult:
    plan: WorkoutPlan
    report: ValidationReport
    exclusions: dict[str, list[str]]  # exercício -> motivos
    alternatives: dict[str, list[tuple[str, float]]]  # "dia:exercício" -> outros candidatos


class PlanGenerator:
    def __init__(self, exercises: list[Exercise] | None = None, rules: dict | None = None,
                 weights: dict | None = None):
        self.exercises = sorted(exercises or load_exercises(), key=lambda e: e.id)
        self.by_id = {e.id: e for e in self.exercises}
        self.rules = rules or load_rules()
        self.weights = validate_weights(weights) if weights else load_weights()

    def generate(self, profile: UserProfile, seed: int = 0) -> GenerationResult:
        if profile.missing_fields():
            raise IncompleteProfileError(profile.missing_fields())
        unknown = sorted(set(profile.excluded_exercises + profile.preferred_exercises)
                         - set(self.by_id))
        if unknown:  # ignorar uma exclusão mal escrita seria violá-la
            raise ValueError(f"exercícios desconhecidos: {unknown}")

        exclusions = {e.id: r for e in self.exercises if (r := violations(e, profile))}
        eligible = [e for e in self.exercises if e.id not in exclusions]
        self._check_feasibility(profile, eligible)

        days = choose_days(profile)
        failures, valid = [], []
        for split_score, candidate, reasons in rank_splits(profile, days, self.rules):
            sessions, alternatives = self._build_week(profile, eligible, days, candidate, seed)
            plan = WorkoutPlan(user_id=profile.user_id, split=candidate["split"], seed=seed,
                               split_reasons=reasons, sessions=sessions)
            report = validate_plan(plan, profile, self.by_id, self.rules)
            if not report.is_valid:
                failures.append(f"{candidate['id']}: {'; '.join(report.errors)}")
                continue
            coverage = self._coverage(sessions)
            plan.split_reasons = reasons + [f"cobertura muscular obtida: {coverage:.2f}"]
            total = split_score + self.rules["split_coverage_weight"] * coverage
            valid.append((total, GenerationResult(plan, report, exclusions, alternatives)))
        if valid:  # max() devolve o primeiro em caso de empate
            return max(valid, key=lambda item: item[0])[1]
        raise InfeasiblePlanError(
            "Não encontrei um plano válido com estas restrições. Experimenta aumentar a "
            "duração, mudar os dias ou reduzir as exclusões.", proven=False, details=failures)

    def _coverage(self, sessions) -> float:
        """Fração, entre 0 e 1, da meta de duas presenças semanais por grupo principal."""
        target = min(2, len(sessions))
        muscles = self.rules["major_muscles"]
        hits = [{self.by_id[p.exercise_id].primary_muscle.value for p in s.exercises}
                for s in sessions]
        return sum(min(target, sum(m in h for h in hits)) for m in muscles) / (target * len(muscles))

    def _check_feasibility(self, profile, eligible):
        minimum = self.rules["min_exercises_per_session"]
        if len(eligible) < minimum:
            raise InfeasiblePlanError(
                "Há menos exercícios elegíveis do que o mínimo por sessão. Revê o equipamento, "
                "o local ou os exercícios excluídos.", proven=True)
        cheapest = sorted(
            (prescribe(e, profile, self.rules, self.rules["min_sets"], True) for e in eligible),
            key=lambda p: exercise_seconds(p, self.by_id[p.exercise_id]))[:minimum]
        if session_seconds(cheapest, self.by_id, self.rules) > profile.session_duration_minutes * 60:
            raise InfeasiblePlanError(
                "A duração indicada não chega para o mínimo de exercícios, aquecimento e "
                "descansos. Precisas de sessões mais longas.", proven=True)

    def _build_week(self, profile, eligible, days, candidate, seed):
        state, trained, sessions, alternatives = WeekState(), {}, [], {}
        for day, focus in zip(days, candidate["sessions"]):
            busy = set().union(*[m for d, m in trained.items() if adjacent(d, day)])
            # Reparação: normal -> séries mínimas -> séries e descansos mínimos.
            attempts = []
            for sets, short_rest in ((None, False), (self.rules["min_sets"], False),
                                     (self.rules["min_sets"], True)):
                built = self._build_session(profile, eligible, focus, state, busy, seed,
                                            sets, short_rest)
                attempts.append(built)
                if built[3] == 0 and len(built[0]) >= self.rules["min_exercises_per_session"]:
                    break
            chosen, others, new_state, _ = min(
                attempts, key=lambda a: (len(a[0]) < self.rules["min_exercises_per_session"], a[3]))
            state = new_state
            trained[day] = {self.by_id[p.exercise_id].primary_muscle.value for p in chosen
                            if self.by_id[p.exercise_id].exercise_type != "cardio"}
            alternatives.update({f"{day.value}:{k}": v for k, v in others.items()})
            sessions.append(WorkoutSession(
                day=day, focus=focus, exercises=chosen,
                estimated_duration_seconds=session_seconds(chosen, self.by_id, self.rules)))
        return sessions, alternatives

    def _build_session(self, profile, eligible, focus, week, busy, seed, sets, short_rest):
        rules = self.rules
        state = WeekState(week.sets_per_muscle.copy(), week.uses.copy())
        chosen, others, missed = [], {}, 0
        limit = profile.session_duration_minutes * 60
        max_sets = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
        requested = "cardio" in profile.training_preferences or any(
            self.by_id[i].movement_pattern == "cardio" for i in profile.preferred_exercises)
        cardio_wanted = requested or rules["goals"][profile.training_goal.value]["cardio_seconds"] > 0
        maximum = rules["max_exercises_per_session"]

        for slot in rules["session_templates"][focus]:
            is_cardio = slot["patterns"] == ["cardio"]
            if is_cardio and not cardio_wanted:
                continue
            # Se o utilizador pediu cardio, guarda-lhe o último lugar da sessão.
            if len(chosen) >= (maximum - 1 if requested and not is_cardio else maximum):
                continue
            options = []
            for exercise in eligible:
                if (exercise.movement_pattern.value not in slot["patterns"]
                        or (slot["muscles"] and exercise.primary_muscle.value not in slot["muscles"])
                        or any(p.exercise_id == exercise.id for p in chosen)
                        or trains_recovering_muscle(exercise, busy, rules)):
                    continue
                planned = prescribe(exercise, profile, rules, sets, short_rest)
                if (exercise.exercise_type != "cardio" and
                        state.sets_per_muscle[exercise.primary_muscle] + planned.sets > max_sets):
                    continue
                options.append((exercise, planned, exercise_seconds(planned, exercise)))
            if is_cardio:
                # O cardio pedido pelo utilizador ganha; senão, preferir cardio contínuo.
                for ids in (profile.preferred_exercises, rules["continuous_cardio"]):
                    if narrowed := [o for o in options if o[0].id in ids]:
                        options = narrowed
                        break
            if not options:
                missed += slot["required"]
                continue
            times = [o[2] for o in options]
            ranked = []
            for exercise, planned, seconds in options:
                planned.score = score(exercise, profile, state, rules, self.weights, seconds,
                                      min(times))
                tie = hashlib.sha256(f"{seed}:{exercise.id}".encode()).hexdigest()
                ranked.append((-planned.score.total, tie, exercise, planned))
            ranked.sort(key=lambda item: item[:2])
            for _, _, exercise, planned in ranked:
                if session_seconds(chosen + [planned], self.by_id, rules) > limit:
                    continue
                chosen.append(planned)
                state.uses[exercise.id] += 1
                if exercise.exercise_type != "cardio":
                    state.sets_per_muscle[exercise.primary_muscle] += planned.sets
                others[exercise.id] = [(e.id, p.score.total) for _, _, e, p in ranked
                                       if e.id != exercise.id][:3]
                break
            else:
                missed += slot["required"]
        return chosen, others, state, missed


if __name__ == "__main__":
    generator = PlanGenerator()
    demo = UserProfile(training_goal="hypertrophy", experience_level="intermediate",
                       available_days=["monday", "wednesday", "friday"],
                       session_duration_minutes=60, training_location="home_equipment",
                       available_equipment=["dumbbells", "bench"])
    result = generator.generate(demo)
    print(result.plan.split.value, result.plan.split_reasons)
    for day, session in result.plan.week():
        if session is None:
            print(f"\n{day.value}: Dia de descanso")
            continue
        print(f"\n{session.day.value} [{session.focus}] ~{session.estimated_duration_seconds // 60} min")
        for p in session.exercises:
            amount = f"{p.reps_min}-{p.reps_max}" if p.reps_min else f"{p.duration_seconds}s"
            print(f"  {generator.by_id[p.exercise_id].name.pt_PT}: {p.sets}x{amount}, "
                  f"descanso {p.rest_seconds}s, pontuação {p.score.total:.2f}")
    print("\nAvisos:", result.report.warnings)
