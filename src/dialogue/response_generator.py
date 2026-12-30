"""NLG por modelos de texto: tudo o que se afirma sobre o plano vem dos dados do algoritmo."""
import json

from src.models.workout import WorkoutPlan, WorkoutSession
from src.utils.config import ROOT_DIR

T = json.loads((ROOT_DIR / "locales" / "pt_PT.json").read_text(encoding="utf-8"))


def session_text(day, session: WorkoutSession | None, by_id: dict) -> str:
    name = T["days"][day.value]
    if session is None:
        return T["rest_day"].format(day=name)
    lines = [f"{name} (cerca de {session.estimated_duration_seconds // 60} min)"]
    for p in session.exercises:
        amount = f"{p.reps_min}-{p.reps_max}" if p.reps_min else f"{p.duration_seconds} s"
        lines.append(f"  - {by_id[p.exercise_id].name.pt_PT}: {p.sets} x {amount}, "
                     f"descanso {p.rest_seconds} s")
    return "\n".join(lines)


def plan_text(plan: WorkoutPlan, by_id: dict) -> str:
    return "\n".join(session_text(day, session, by_id) for day, session in plan.week())


def warnings_text(warnings: list[str]) -> str:
    keys = dict.fromkeys(w.split(":")[0] for w in warnings)
    return T["warnings"].format(items="; ".join(T["warning_labels"][k] for k in keys)) if keys else ""
