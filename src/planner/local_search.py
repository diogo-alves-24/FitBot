"""Pesquisa local por melhor melhoria. Cada vizinho altera uma só sessão."""
from collections import Counter

from src.planner.constraints import trains_recovering_muscle
from src.planner.split_selector import adjacent
from src.planner.plan_validator import validate_plan
from src.planner.scoring import WeekState, score, user_preferences
from src.planner.volume_manager import exercise_seconds, prescribe, session_seconds

LOWER = {"quads", "glutes", "hamstrings", "calves", "adductors", "abductors"}
PUSH = {"chest", "front_delts", "side_delts", "triceps"}
PULL = {"lats", "upper_back", "rear_delts", "biceps", "forearms", "lower_back"}
REGIONS = {"upper": PUSH | PULL, "lower": LOWER, "legs": LOWER, "push": PUSH, "pull": PULL}


def style_ids(profile, catalog):
    if not set(profile.training_preferences) - {"cardio"}:
        return set()
    return {e.id for e in catalog.values() if user_preferences(e, profile) == 0.9}


def quality(plan, profile, catalog, rules, avoid, styles=None):
    if styles is None:
        styles = style_ids(profile, catalog)
    frequency, volume, ids = Counter(), Counter(), Counter()
    patterns = set()
    style = 0
    for session in plan.sessions:
        direct = set()
        for item in session.exercises:
            ex = catalog[item.exercise_id]
            ids[ex.id] += 1
            if ex.exercise_type != "cardio":
                if ex.id in styles:
                    style += 1
                direct.add(ex.primary_muscle)
                volume[ex.primary_muscle] += item.sets
                patterns.add(ex.movement_pattern)
        frequency.update(direct)
    major = sum(3 * bool(frequency[m]) + (frequency[m] >= 2) for m in rules["major_muscles"])
    priority = sum(6 * min(frequency[m], 2) + 0.25 * min(volume[m], 8)
                   for m in profile.priority_muscle_groups)
    preferred = 5 * len(set(profile.preferred_exercises) & ids.keys())
    novelty = len(ids.keys() - avoid) if avoid else 0
    return (major + priority + preferred + 0.6 * style + len(frequency) + 2 * len(patterns)
            + 0.2 * (len(ids) - ids.total()) + 0.5 * novelty)


def neighbours(plan, profile, eligible, generator):
    rules, catalog = generator.rules, generator.by_id
    for i, session in enumerate(plan.sessions):
        items = session.exercises
        used = {p.exercise_id for p in items}
        region = REGIONS.get(session.focus)
        busy = {catalog[p.exercise_id].primary_muscle for s in plan.sessions
                if adjacent(session.day, s.day) for p in s.exercises}
        cap = rules["max_weekly_sets_per_muscle"][profile.experience_level.value]
        limit = min(profile.session_duration_minutes, session.duration_limit_minutes or 180)
        for j in range(len(items) + 1):
            old = items[j] if j < len(items) else None
            if old and catalog[old.exercise_id].exercise_type == "cardio":
                continue
            if not old and len(items) >= rules["max_exercises_per_session"]:
                continue
            week = WeekState()
            for day in plan.sessions:
                for p in day.exercises:
                    if p is not old:
                        week.uses[p.exercise_id] += 1
                        week.sets_per_muscle[catalog[p.exercise_id].primary_muscle] += p.sets
            options = []
            for ex in eligible:
                if ex.id in used or ex.exercise_type == "cardio":
                    continue
                if region and ex.primary_muscle not in region and ex.movement_pattern != "core":
                    continue
                if (old and catalog[old.exercise_id].movement_pattern != ex.movement_pattern
                        and any(s["required"] and catalog[old.exercise_id].movement_pattern
                                in s["patterns"] for s in rules["session_templates"][session.focus])):
                    continue
                sets = old.sets if old else rules["min_sets"]
                if (week.sets_per_muscle[ex.primary_muscle] + sets > cap
                        or trains_recovering_muscle(ex, busy, rules)):
                    continue
                new = prescribe(ex, profile, rules, sets)
                changed = items.copy()
                if old:
                    changed[j] = new
                else:
                    pos = next((k for k, p in enumerate(items)
                                if catalog[p.exercise_id].exercise_type == "cardio"), len(items))
                    changed.insert(pos, new)
                seconds = session_seconds(changed, catalog, rules)
                if seconds <= limit * 60:
                    options.append((ex, new, changed, seconds, exercise_seconds(new, ex)))
            fastest = min((o[-1] for o in options), default=0)
            for ex, new, changed, seconds, cost in options:
                sessions = plan.sessions.copy()
                sessions[i] = session.model_copy(update=dict(
                    exercises=changed, estimated_duration_seconds=seconds))
                candidate = plan.model_copy(update={"sessions": sessions})
                yield candidate, session.day, old, new, week, cost, fastest


def improve(plan, profile, eligible, generator, alternatives, avoid, rounds=5):
    catalog, rules = generator.by_id, generator.rules
    styles = style_ids(profile, catalog)
    current = quality(plan, profile, catalog, rules, avoid, styles)
    trace = []
    for _ in range(rounds):
        best = None
        best_key = (current, -1)
        for candidate, day, old, new, week, cost, fastest in neighbours(
                plan, profile, eligible, generator):
            value = quality(candidate, profile, catalog, rules, avoid, styles)
            if value <= current or value < best_key[0]:
                continue
            new.score = score(catalog[new.exercise_id], profile, week, rules,
                              generator.weights, cost, fastest)
            key = (value, new.score.total)
            if key > best_key and validate_plan(candidate, profile, catalog, rules).is_valid:
                best_key = key
                best = candidate, day, old, new
        if best is None:
            break
        plan, day, old, new = best
        if old:
            alternatives.pop(f"{day.value}:{old.exercise_id}", None)
        before = catalog[old.exercise_id].name.pt_PT if old else "Lugar livre"
        trace.append(f"{before} → {catalog[new.exercise_id].name.pt_PT} "
                     f"({current:.2f} → {best_key[0]:.2f} pontos semanais)")
        current = best_key[0]
    return plan, trace
