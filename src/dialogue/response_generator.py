"""NLG por modelos de texto: tudo o que se afirma sobre o plano vem dos dados do algoritmo."""
import json

from src.models.workout import WorkoutPlan, WorkoutSession
from src.utils.config import ROOT_DIR

T = json.loads((ROOT_DIR / "locales" / "pt_PT.json").read_text(encoding="utf-8"))


MUSCLES = dict(chest="Peito", upper_back="Costas", lats="Dorsais", lower_back="Lombares",
               front_delts="Ombro anterior", side_delts="Ombro lateral", rear_delts="Ombro posterior",
               biceps="Bíceps", triceps="Tríceps", forearms="Antebraços", abs="Abdominais",
               obliques="Oblíquos", glutes="Glúteos", quads="Quadríceps", hamstrings="Posteriores da coxa",
               calves="Gémeos", adductors="Adutores", abductors="Abdutores", cardiovascular="Cardio")


def warmup(session, by_id):
    """Usa os movimentos reais, incluindo depois de uma substituição."""
    moves = {}
    for item in session.exercises:
        ex = by_id[item.exercise_id]
        if ex.exercise_type == "strength":
            moves.setdefault(ex.movement_pattern, ex.name.pt_PT)
    names = list(moves.values())[:3]
    seconds = session.warmup_seconds
    if not seconds:
        return ""
    if not names:
        return f"Aquecimento · {seconds} s de mobilidade suave e progressiva"
    general = seconds // 3
    block, rest = divmod(seconds - general, len(names))
    practice = ", ".join(f"{name} ({block + int(i < rest)} s)" for i, name in enumerate(names))
    return (f"Aquecimento · {general} s de mobilidade geral. "
            f"Ensaia os movimentos sem carga adicional, com pausas dentro de cada bloco — {practice}.")


def session_text(day, session: WorkoutSession | None, by_id: dict) -> str:
    name = T["days"][day.value]
    if session is None:
        return T["rest_day"].format(day=name)
    lines = [f"{name} (cerca de {(session.estimated_duration_seconds + 59) // 60} min)"]
    if preparation := warmup(session, by_id):
        lines.append("  " + preparation)
    for p in session.exercises:
        if (by_id[p.exercise_id].exercise_type == "cardio" and p.sets == 1
                and p.duration_seconds and p.duration_seconds % 60 == 0):
            lines.append(f"  - {by_id[p.exercise_id].name.pt_PT}: {p.duration_seconds // 60} min de cardio")
            continue
        amount = f"{p.reps_min}-{p.reps_max}" if p.reps_min else f"{p.duration_seconds} s"
        lines.append(f"  - {by_id[p.exercise_id].name.pt_PT}: {p.sets} x {amount}, "
                     f"descanso {p.rest_seconds} s")
    return "\n".join(lines)


def plan_text(plan: WorkoutPlan, by_id: dict) -> str:
    return "\n\n".join(session_text(day, session, by_id) for day, session in plan.week())


PATTERNS = {"squat": "agachamento", "lunge": "afundo", "hip_hinge": "extensão da anca",
            "horizontal_push": "empurrar na horizontal", "vertical_push": "empurrar na vertical",
            "horizontal_pull": "puxar na horizontal", "vertical_pull": "puxar na vertical",
            "knee_dominant": "movimentos de joelho", "core": "estabilidade do tronco"}


def warnings_text(warnings: list[str]) -> str:
    labels = dict(T["warning_labels"], indirect_volume="o trabalho indireto aumenta a carga semanal",
                  indirect_recovery="há músculos trabalhados direta e indiretamente em dias seguidos")
    notes = []
    for warning in warnings:
        key, _, detail = warning.partition(": ")
        if key == "unavailable_movement":
            day, _, patterns = detail.partition(": ")
            label = " ou ".join(PATTERNS.get(p, p) for p in patterns.split("/"))
            notes.append(f"{T['days'].get(day, day)} — sem opção compatível para {label}")
        elif key in ("priority_missing", "muscle_without_direct_work"):
            prefix = "Prioridade sem trabalho direto" if key == "priority_missing" else "Sem trabalho direto"
            notes.append(prefix + " — " + MUSCLES.get(detail, detail))
        elif key == "missing_pattern":
            notes.append("Falta na semana — " + PATTERNS.get(detail, detail))
        elif key == "session_much_shorter_than_available":
            notes.append(f"{T['days'].get(detail, detail)} — a sessão fica abaixo do tempo disponível")
        else:
            notes.append(labels.get(key, "Revê as restrições do plano"))
    return "\n".join("• " + note[0].upper() + note[1:] for note in dict.fromkeys(notes))
