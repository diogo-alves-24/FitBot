"""Escolha dos dias de treino e ordenação das divisões semanais candidatas."""
from itertools import combinations

from src.models.user_profile import UserProfile, Weekday

WEEK = list(Weekday)
REGIONS = {"upper": {"push", "pull"}, "lower": {"legs"}, "push": {"push"}, "pull": {"pull"},
           "legs": {"legs"}}
DEFAULT_DAYS = {1: [0], 2: [0, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 4, 5],
                6: [0, 1, 2, 3, 4, 5]}


def adjacent(a: Weekday, b: Weekday) -> bool:
    """Dias consecutivos, contando domingo → segunda."""
    return (WEEK.index(a) - WEEK.index(b)) % 7 in (1, 6)


def choose_days(profile: UserProfile) -> list[Weekday]:
    count = profile.effective_sessions
    if not profile.available_days:
        return [WEEK[i] for i in DEFAULT_DAYS[count]]
    available = sorted(profile.available_days, key=WEEK.index)

    def spacing(days):
        indexes = [WEEK.index(d) for d in days]
        gaps = [(b - a) % 7 or 7 for a, b in zip(indexes, indexes[1:] + indexes[:1])]
        return (min(gaps), -gaps.count(1))

    return list(max(combinations(available, count), key=spacing))


def recovery_conflicts(sequence: list[str], days: list[Weekday]) -> int:
    regions = [REGIONS.get(name, {"push", "pull", "legs"}) for name in sequence]
    return sum(1 for i, j in combinations(range(len(days)), 2)
               if adjacent(days[i], days[j]) and regions[i] & regions[j])


def rank_splits(profile: UserProfile, days: list[Weekday], rules: dict) -> list[tuple]:
    """Devolve (pontuação, candidato, motivos), do melhor para o pior."""
    ranked = []
    for candidate in rules["splits"][str(len(days))]:
        level = candidate["level_affinity"][profile.experience_level.value]
        goal = candidate["goal_affinity"].get(profile.training_goal.value, 0.6)
        conflicts = recovery_conflicts(candidate["sessions"], days)
        preferred = profile.preferred_split is not None and profile.preferred_split == candidate["split"]
        total = 0.6 * level + 0.4 * goal - 0.5 * conflicts + (1.0 if preferred else 0.0)
        reasons = [f"adequação ao nível: {level:.2f}", f"adequação ao objetivo: {goal:.2f}",
                   f"sessões sobrepostas em dias consecutivos: {conflicts}"]
        if preferred:
            reasons.append("divisão pedida pelo utilizador")
        ranked.append((total, candidate, reasons))
    return sorted(ranked, key=lambda item: -item[0])  # ordenação estável: empate = ordem do JSON
