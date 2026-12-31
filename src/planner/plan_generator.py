"""Construção gulosa, reparação limitada e pesquisa local da semana."""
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
from src.planner.volume_manager import exercise_seconds, prescribe, session_seconds, wants_cardio
from src.planner.local_search import improve, quality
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

    def alternative(self, profile, current):
        """Reconstrução independente, com bónus para exercícios novos."""
        return self.generate(profile, current.seed + 1, alternative_to=current)

    def generate(self, profile: UserProfile, seed: int = 0, *,
                 alternative_to: WorkoutPlan | None = None) -> GenerationResult:
        def signature(plan):
            return {(s.day, p.exercise_id) for s in plan.sessions for p in s.exercises}

        original = signature(alternative_to) if alternative_to else set()
        avoid = {eid for _, eid in original}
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
            if not report.is_valid and any(e.startswith(("required_movement", "cardio_required",
                                                        "exercise_count")) for e in report.errors):
                plan.sessions, alternatives = self._build_week(
                    profile, eligible, days, candidate, seed, compact=True)
                sessions = plan.sessions
                report = validate_plan(plan, profile, self.by_id, self.rules)
            if not report.is_valid:
                failures.append(f"{candidate['id']}: {'; '.join(report.errors)}")
                continue
            if (profile.session_duration_minutes >= self.rules["long_session_minutes"]
                    and profile.experience_level != "beginner"):
                self._extend_sessions(plan, profile, report)
                report = validate_plan(plan, profile, self.by_id, self.rules)
                if not report.is_valid:
                    failures.append(f"{candidate['id']}: {'; '.join(report.errors)}")
                    continue
            if alternative_to:
                limits = {s.day: s.duration_limit_minutes for s in alternative_to.sessions}
                for session in plan.sessions:
                    session.duration_limit_minutes = limits.get(session.day)
                if not validate_plan(plan, profile, self.by_id, self.rules).is_valid:
                    continue
            plan, trace = improve(plan, profile, eligible, self, alternatives, avoid)
            if alternative_to and signature(plan) == original:
                continue
            report = validate_plan(plan, profile, self.by_id, self.rules)
            coverage = self._coverage(plan.sessions)
            plan.split_reasons = reasons + [f"cobertura muscular obtida: {coverage:.2f}"]
            total = split_score + self.rules["split_coverage_weight"] * coverage
            total += 0.015 * quality(plan, profile, self.by_id, self.rules, avoid)
            plan.split_reasons += [f"Pesquisa local — {len(trace)} alterações aceites", *trace]
            valid.append((total, GenerationResult(plan, report, exclusions, alternatives)))
        if valid:  # max() devolve o primeiro em caso de empate
            return max(valid, key=lambda item: item[0])[1]
        if alternative_to:
            raise InfeasiblePlanError("Não encontrei uma semana diferente com estas restrições.",
                                      proven=False, details=failures)
        if profile.cardio_minutes:
            raise InfeasiblePlanError(
                f"Não encontrei uma semana válida com {profile.cardio_minutes} minutos de cardio "
                f"em cada sessão de {profile.session_duration_minutes} minutos. "
                "Podes reduzir o cardio ou aumentar a duração total.", proven=False, details=failures)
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
        if profile.cardio_minutes and profile.cardio_minutes >= profile.session_duration_minutes:
            raise InfeasiblePlanError(
                f"Os {profile.cardio_minutes} minutos de cardio não deixam tempo para o resto "
                f"do treino numa sessão de {profile.session_duration_minutes} minutos. "
                "Pede menos cardio ou indica uma duração total maior.", proven=True)
        if profile.cardio_minutes and not any(e.id in self.rules["continuous_cardio"] for e in eligible):
            raise InfeasiblePlanError(
                "Não há opções de cardio contínuo compatíveis com o local, equipamento e exclusões.",
                proven=True)
        if wants_cardio(profile, self.by_id) and not any(e.exercise_type == "cardio" for e in eligible):
            raise InfeasiblePlanError("Não há cardio compatível com estas restrições.", proven=True)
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

    def _extend_sessions(self, plan, profile, report):
        """Distribui uma série adicional de cada vez, apenas se houver margem."""
        limit = profile.session_duration_minutes * 60
        cap = self.rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
        load = report.weighted_sets.copy()
        for session in plan.sessions:
            for item in session.exercises:
                if session.estimated_duration_seconds >= limit * self.rules["long_session_target_fraction"]:
                    break
                e = self.by_id[item.exercise_id]
                if e.exercise_type != "strength" or item.sets >= self.rules["long_session_max_sets"]:
                    continue
                extra = {m: self.rules["secondary_set_weight"] for m in e.secondary_muscles}
                extra[e.primary_muscle] = 1
                if any(load[m] + amount > cap for m, amount in extra.items()):
                    continue
                item.sets += 1
                seconds = session_seconds(session.exercises, self.by_id, self.rules)
                if seconds > limit:
                    item.sets -= 1
                    continue
                load.update(extra)
                session.estimated_duration_seconds = seconds

    def _build_week(self, profile, eligible, days, candidate, seed, compact=False):
        state, trained, sessions, alternatives = WeekState(), {}, [], {}
        for day, focus in zip(days, candidate["sessions"]):
            busy = set().union(*[m for d, m in trained.items() if adjacent(d, day)])
            # Reparação: normal -> séries mínimas -> séries e descansos mínimos.
            attempts = []
            modes = [(self.rules["min_sets"], False), (self.rules["min_sets"], True)]
            if not compact:
                modes.insert(0, (None, False))
            for sets, short_rest in modes:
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
                day=day, focus=focus, exercises=chosen, warmup_seconds=self.rules["warmup_seconds"],
                estimated_duration_seconds=session_seconds(chosen, self.by_id, self.rules)))
        return sessions, alternatives

    def _build_session(self, profile, eligible, focus, week, busy, seed, sets, short_rest):
        rules = self.rules
        state = WeekState(week.sets_per_muscle.copy(), week.uses.copy())
        chosen, others, missed = [], {}, 0
        limit = profile.session_duration_minutes * 60
        max_sets = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
        requested = wants_cardio(profile, self.by_id)
        cardio_wanted = requested or rules["goals"][profile.training_goal.value]["cardio_seconds"] > 0
        maximum = rules["max_exercises_per_session"]

        slots = rules["session_templates"][focus]
        # Reservar primeiro o tempo real, incluindo preparação e transições.
        if requested:
            slots = sorted(slots, key=lambda s: s["patterns"] != ["cardio"])
        for slot in slots:
            is_cardio = slot["patterns"] == ["cardio"]
            if is_cardio and not cardio_wanted:
                continue
            if len(chosen) >= maximum:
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
                if requested:
                    options = [o for o in options if session_seconds(
                        chosen + [o[1]], self.by_id, rules) <= limit]
                if profile.cardio_minutes:
                    options = [o for o in options if o[0].id in rules["continuous_cardio"]]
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
        if requested:
            chosen.sort(key=lambda p: self.by_id[p.exercise_id].exercise_type == "cardio")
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
