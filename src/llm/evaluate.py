"""Avaliação reproduzível da extração e de conversas em pt-PT."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from src.dialogue import fallback_nlu
from src.dialogue.dialogue_manager import DialogueManager
from src.dialogue.operations import interpret
from src.llm.base_provider import LLMError
from src.llm.factory import create_provider
from src.llm.structured_output import extract
from src.models.conversation import ConversationState
from src.utils.config import DATA_DIR, load_settings
from src.services.exercise_service import normalize


def pairs(case):
    """Cada item de uma lista conta uma vez. Distingue acrescentar de remover."""
    fields = dict(case.get("slots", {}))
    for key in ("target_day", "target_exercise", "ambiguous_fields", "slot_removals",
                "second_day", "target_minutes", "target_version", "replacement_exercise",
                "replacement_equipment", "target_muscle"):
        if case.get(key):
            fields[key] = case[key]
    for key, items in case.get("list_removals", {}).items():
        fields["remove:" + key] = items
    return {(key, normalize(item) if key in {"target_exercise", "replacement_exercise"} else item)
            for key, values in fields.items()
            for item in (values if isinstance(values, list) else [values])}


def ratio(a, b):
    return round(a / b, 4) if b else None


class Metrics:
    def __init__(self):
        self.count = self.correct = self.hits = self.predicted = self.expected = 0

    def add(self, match, actual, gold):
        self.count += 1
        self.correct += match
        self.hits += len(actual & gold)
        self.predicted += len(actual)
        self.expected += len(gold)

    def report(self):
        return dict(cases=self.count, intent_accuracy=ratio(self.correct, self.count),
                    slot_precision=ratio(self.hits, self.predicted),
                    slot_recall=ratio(self.hits, self.expected),
                    slot_f1=ratio(2 * self.hits, self.predicted + self.expected))


class ObservedProvider:
    """Mede o JSON antes da recuperação automática de respostas mal formatadas."""
    def __init__(self, provider):
        self.provider = provider
        self.responses = self.valid_json = 0
        self.raw = []

    def complete(self, system, messages, schema=None):
        text = self.provider.complete(system, messages, schema)
        self.raw.append(text)
        self.responses += 1
        try:
            self.valid_json += isinstance(json.loads(text), dict)
        except ValueError:
            pass
        return text


def score(metrics, case, result):
    got = result.model_dump(exclude_none=True)
    got["slots"] = got.pop("slot_updates")
    actual, gold = pairs(got), pairs(case)
    match = set(result.intents) == {case["intent"]}
    metrics.add(match, actual, gold)
    if not match or actual != gold:
        return dict(intents=result.intents, missing=sorted(gold - actual), extra=sorted(actual - gold))


def evaluate(provider, cases, trace=None):
    observed = ObservedProvider(provider)
    pipeline, model, rules = Metrics(), Metrics(), Metrics()
    valid = fallbacks = 0
    errors = []
    start = perf_counter()
    for case in cases:
        message = case["text"]
        observed.raw.clear()
        by_rules = interpret(message, fallback_nlu.interpret(message))
        rule_error = score(rules, case, by_rules)
        raw_model = None
        try:
            raw_model = extract(observed, [{"role": "user", "content": message}], "{}")
            valid += int(not raw_model.slot_updates._invalid)
            model_error = score(model, case, raw_model)
            result = raw_model
        except LLMError:
            fallbacks += 1
            model_error = "fallback"
            result = by_rules
        error = score(pipeline, case, result)
        if error or rule_error or (model_error and raw_model):
            errors.append(dict(expected=case, model=model_error, rules=rule_error, pipeline=error))
        if trace is not None:
            trace.append(dict(text=message, responses=list(observed.raw),
                              source="llm" if raw_model is not None else "regras",
                              pipeline=result.model_dump(exclude_none=True)))
    n = len(cases)
    return dict(**pipeline.report(), model_only=model.report(), rules_only=rules.report(),
                json_validity=ratio(observed.valid_json, observed.responses),
                valid_model_output=ratio(valid, n), fallback_rate=ratio(fallbacks, n),
                mean_ms=round((perf_counter() - start) * 1000 / n, 2),
                errors=errors)


BASE = dict(training_goal="strength", experience_level="intermediate",
            sessions_per_week=3, session_duration_minutes=45, training_location="full_gym")
REQUEST = "Quero um plano de força, intermédio, 3 dias, 45 minutos, no ginásio"
# Cada passo contém o estado esperado após a mensagem e a existência de plano.
DIALOGUES = [
    [("Quero um plano", {}, False), ("Força", {"training_goal": "strength"}, False),
     ("Intermédio", dict(training_goal="strength", experience_level="intermediate"), False),
     ("Três", {k: BASE[k] for k in list(BASE)[:3]}, False),
     ("45 minutos", {k: BASE[k] for k in list(BASE)[:4]}, False), ("Ginásio", BASE, True)],
    [(REQUEST, BASE, True), ("Afinal 60 minutos", BASE | dict(session_duration_minutes=60), True),
     ("Não", BASE, True)],
    [(REQUEST, BASE, True), ("Apaga o plano", BASE, True), ("Sim", BASE, False)],
    [(REQUEST, BASE, True), ("Mostra segunda", BASE, True), ("E quarta?", BASE, True)],
    [("Tenho 15 anos", {}, False), (REQUEST, {}, False)],
    [(REQUEST.replace("45", "45 ou 60"), {k: v for k, v in BASE.items()
                                          if k != "session_duration_minutes"}, False),
     ("A segunda opção", BASE | dict(session_duration_minutes=60), True)],
]


# Os seis primeiros cenários mantêm a comparação com a versão 3.1.
EXTRA = [
    [(REQUEST, BASE, True), ("Apaga o plano", BASE, True), ("Não", BASE, True)],
    [(REQUEST, BASE, True), ("Afinal 4 dias", BASE | dict(sessions_per_week=4), True),
     ("Cancelar", BASE, True)],
    [(REQUEST, BASE, True), ("Afinal 75 minutos", BASE | dict(session_duration_minutes=75), True),
     ("Confirmo", BASE | dict(session_duration_minutes=75), True)],
    [(REQUEST, BASE, True), ("Qual é o treino de domingo?", BASE, True)],
    [(REQUEST, BASE, True), ("Mostra o plano", BASE, True)],
    [(REQUEST, BASE, True), ("Não quero fazer agachamentos.", BASE, True), ("Não", BASE, True)],
    [("Tenho dores no ombro", {}, False), (REQUEST, {}, False)],
    [("Quero treinar no exterior", {"training_location": "outdoor"}, False)],
    [("Treino em casa com halteres e banco", {"training_location": "home_equipment"}, False),
     ("Não tenho banco", {"training_location": "home_equipment"}, False)],
    [("Quero um plano", {}, False), ("Cancelar", {}, False)],
    [("Preciso de um plano de hipertrofia", {"training_goal": "hypertrophy"}, False),
     ("Afinal prefiro força", {"training_goal": "strength"}, False)],
    [("Quero um plano de força", {"training_goal": "strength"}, False),
     ("Sou principiante", {"training_goal": "strength", "experience_level": "beginner"}, False)],
    [(REQUEST.replace("3 dias", "3 ou 4 dias"), {k: v for k, v in BASE.items()
                                               if k != "sessions_per_week"}, False),
     ("A primeira opção", BASE, True)],
    [(REQUEST, BASE, True), ("Afinal 12 dias", BASE, True)],
]


def action_matches(message, state, original, reply):
    if message == "Mostra segunda":
        return reply.startswith("Segunda-feira")
    if message == "E quarta?":
        return reply.startswith("Quarta-feira")
    if message == "Qual é o treino de domingo?":
        return reply.startswith("Domingo")
    if message == "Mostra o plano":
        return "Segunda-feira" in reply and "Domingo" in reply
    if message in ("Não", "Cancelar"):
        return (state.plan == original and not state.awaiting_confirmation
                and not state.active_task and not state.profile.excluded_exercises)
    if message == "Apaga o plano":
        return state.awaiting_confirmation == "reset"
    if message == "Sim":
        return state.profile.current_plan_id is None
    if message == "Confirmo":
        return state.plan != original and state.plan and state.plan.plan_id == state.profile.current_plan_id
    if message in ("Tenho 15 anos", "Tenho dores no ombro"):
        return state.safety_blocked
    if message == "Não quero fazer agachamentos.":
        return state.awaiting_confirmation == "replace" and bool(state.profile.excluded_exercises)
    if message == "Treino em casa com halteres e banco":
        return set(state.profile.available_equipment or []) == {"bench", "dumbbells"}
    if message == "Não tenho banco":
        return state.profile.available_equipment == ["dumbbells"]
    if message == "Afinal 12 dias":
        return not state.awaiting_confirmation and state.plan == original
    return True


def evaluate_dialogues(provider, dialogues=None, trace=None):
    dialogues = DIALOGUES + EXTRA if dialogues is None else dialogues
    observed = ObservedProvider(provider)
    bot = DialogueManager(observed)
    hits = total = successes = fallbacks = 0
    failures = []
    for index, dialogue in enumerate(dialogues, 1):
        state = ConversationState()
        ok = True
        original = None
        for message, expected, planned in dialogue:
            observed.raw.clear()
            reply = bot.handle(state, message)
            fallbacks += bot.nlu_source == "regras"
            if original is None and state.plan:
                original = state.plan
            actual = {k: getattr(state.profile, k) for k in BASE if getattr(state.profile, k) is not None}
            total += 1
            hits += actual == expected
            passed = bool(actual == expected and bool(state.plan) == planned
                          and action_matches(message, state, original, reply))
            if not passed:
                failures.append([index, message])
                ok = False
            if trace is not None:
                trace.append(dict(dialogue=index, text=message, responses=list(observed.raw),
                                  nlu=bot.last_nlu.model_dump(exclude_none=True) if bot.last_nlu else None,
                                  expected=expected, actual=actual, passed=passed, source=bot.nlu_source))
        successes += ok
    return dict(dialogues=len(dialogues), turns=total, dialogue_fallbacks=fallbacks, joint_goal_accuracy=ratio(hits, total),
                task_success=ratio(successes, len(dialogues)), failed_steps=failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="limita os casos isolados")
    parser.add_argument("--split", choices=["dev", "validation", "test", "operations"], default="dev")
    parser.add_argument("--dialogues", choices=["all", "original", "none"], default="all")
    parser.add_argument("--trace", type=Path, help="guardar respostas originais em JSON")
    parser.add_argument("--rules", action="store_true", help="executar sem LLM")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit deve ser positivo")
    settings = load_settings({}) if args.rules else load_settings()
    provider = create_provider(settings)
    name = "evaluation.json" if args.split == "dev" else f"evaluation_{args.split}.json"
    cases = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    trace = [] if args.trace else None
    report = evaluate(provider, cases[:args.limit], trace)
    if settings.llm_provider == "mock":
        report["valid_model_output"] = None
    report.update(provider=settings.llm_provider, model=getattr(provider, "model", None),
                  split=args.split)
    if args.dialogues != "none":
        scenarios = DIALOGUES if args.dialogues == "original" else DIALOGUES + EXTRA
        report.update(evaluate_dialogues(provider, scenarios, trace))
    if args.trace:
        args.trace.write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if settings.llm_provider != "mock" and report["fallback_rate"] == 1:
        raise SystemExit("Nenhuma extração válida pelo modelo. Verifica python -m src.llm.check.")


if __name__ == "__main__":
    main()
