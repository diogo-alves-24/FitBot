"""Modelos da conversa e do resultado da compreensão de linguagem (NLU)."""
from enum import StrEnum
from typing import Literal

from pydantic import Field, PrivateAttr, ValidationError, field_validator, model_validator

from src.models.exercise import Equipment, Level, Location, MuscleGroup, StrictModel
from src.models.user_profile import Language, Split, TrainingGoal, UserProfile, Weekday
from src.models.workout import WorkoutPlan


class Intent(StrEnum):
    GREET = "greet"
    CREATE_PLAN = "create_plan"
    PROVIDE_INFORMATION = "provide_information"
    SHOW_PLAN = "show_plan"
    SHOW_DAY = "show_day"
    MODIFY_PLAN = "modify_plan"
    REPLACE_EXERCISE = "replace_exercise"
    UNDO_CHANGE = "undo_change"
    SHOW_HISTORY = "show_history"
    SHOW_VERSION = "show_version"
    COMPARE_VERSIONS = "compare_versions"
    SWAP_SESSIONS = "swap_sessions"
    CHANGE_SESSION_DURATION = "change_session_duration"
    SUGGEST_ALTERNATIVES = "suggest_alternatives"
    SHOW_NEXT_SESSION = "show_next_session"
    SHOW_PROFILE = "show_profile"
    EXERCISE_TECHNIQUE = "exercise_technique"
    LIST_EXERCISES = "list_exercises"
    EXCLUDE_EXERCISE = "exclude_exercise"
    INCLUDE_EXERCISE = "include_exercise"
    EXPLAIN_EXERCISE = "explain_exercise"
    EXPLAIN_PLAN = "explain_plan"
    ASK_MUSCLE_GROUP = "ask_muscle_group"
    ASK_TRAINING_QUESTION = "ask_training_question"
    RESET_PLAN = "reset_plan"
    EXPORT_PLAN = "export_plan"
    CONFIRM = "confirm"
    DENY = "deny"
    CANCEL = "cancel"
    HELP = "help"
    GOODBYE = "goodbye"
    OUT_OF_SCOPE = "out_of_scope"
    UNKNOWN = "unknown"


# Campos do perfil que a conversa pode alterar (os identificadores internos ficam de fora).
EDITABLE_SLOTS = frozenset(UserProfile.model_fields) - {"user_id", "current_plan_id"}


LIST_SLOTS = {"available_days", "available_equipment", "preferred_exercises",
              "excluded_exercises", "priority_muscle_groups", "training_preferences"}


class SlotUpdates(StrictModel):
    """Alterações parciais. As restrições entre campos pertencem ao perfil completo."""
    name: str | None = Field(None, max_length=50)
    preferred_language: Language | None = None
    training_goal: TrainingGoal | None = None
    experience_level: Level | None = None
    sessions_per_week: int | None = Field(None, strict=True, ge=1, le=6)
    available_days: list[Weekday] | None = None
    session_duration_minutes: int | None = Field(None, strict=True, ge=15, le=180)
    cardio_minutes: int | None = Field(None, strict=True, ge=1, le=180)
    training_location: Location | None = None
    available_equipment: list[Equipment] | None = None
    preferred_exercises: list[str] | None = None
    excluded_exercises: list[str] | None = None
    priority_muscle_groups: list[MuscleGroup] | None = None
    training_preferences: list[str] | None = None
    preferred_split: Split | None = None
    _invalid: list[str] = PrivateAttr(default_factory=list)

    @model_validator(mode="wrap")
    @classmethod
    def validate_partial(cls, raw, handler):
        try:
            return handler(raw)
        except ValidationError as exc:
            if not isinstance(raw, dict) or set(raw) - EDITABLE_SLOTS:
                raise
            bad = {err["loc"][0] for err in exc.errors() if err["loc"]}
            if not bad:
                raise
            valid = handler({k: v for k, v in raw.items() if k not in bad})
            valid._invalid = sorted(bad)
            return valid

    def changes(self):
        return self.model_dump(exclude_none=True)


class NLUResult(StrictModel):
    """Um campo ausente de `slot_updates` mantém-se; apagar exige `slot_removals`."""

    intents: list[Intent] = Field(min_length=1)
    slot_updates: SlotUpdates = Field(default_factory=SlotUpdates)
    slot_removals: list[str] = Field(default_factory=list)
    list_removals: dict[str, list[str]] = Field(default_factory=dict)  # itens a retirar de listas
    target_day: Weekday | None = None
    target_exercise: str | None = None
    replacement_exercise: str | None = None
    replacement_equipment: Equipment | None = None
    second_day: Weekday | None = None
    target_minutes: int | None = Field(default=None, ge=1, le=999)
    target_version: int | None = Field(default=None, ge=1)
    target_muscle: MuscleGroup | Literal["legs", "arms", "shoulders", "back", "core"] | None = None
    full_catalog: bool = False
    requires_clarification: bool = False
    ambiguous_fields: list[str] = Field(default_factory=list)

    @field_validator("slot_updates", mode="before")
    @classmethod
    def drop_empty_values(cls, value):
        """Os modelos devolvem muitas vezes null ou [] nos campos não mencionados.
        Isso nunca apaga nada: para apagar existe `slot_removals`."""
        if not isinstance(value, dict):
            return value
        return {k: v for k, v in value.items() if k not in EDITABLE_SLOTS or v not in (None, [], "")}

    @field_validator("slot_removals", "list_removals")
    @classmethod
    def only_editable_slots(cls, value):
        unknown = set(value) - EDITABLE_SLOTS
        if unknown:
            raise ValueError(f"campos desconhecidos ou protegidos: {sorted(unknown)}")
        return value

    @model_validator(mode="after")
    def no_contradictions(self):
        if set(self.list_removals) - LIST_SLOTS:
            raise ValueError("list_removals exige campos de lista")
        for key, items in self.list_removals.items():
            if SlotUpdates.model_validate({key: items})._invalid:
                raise ValueError(f"itens inválidos em {key}")
        both = (set(self.slot_updates.changes()) | set(self.list_removals)) & set(self.slot_removals)
        if both:
            raise ValueError(f"campos atualizados e removidos em simultâneo: {sorted(both)}")
        return self


class Message(StrictModel):
    role: Literal["user", "assistant"]
    content: str


class PlanRevision(StrictModel):
    """Cópia independente de uma versão anterior, apenas nesta conversa."""
    plan: WorkoutPlan
    profile: UserProfile
    alternatives: dict[str, list[tuple[str, float]]]
    description: str


class ReplacementContext(StrictModel):
    day: Weekday
    exercise_id: str
    rejected: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ConversationState(StrictModel):
    alternative: PlanRevision | None = None
    addition: PlanRevision | None = None
    addition_target: str | None = None
    revisions: list[PlanRevision] = Field(default_factory=list)
    version_counter: int = 0
    version_description: str = "Plano inicial"
    pending_edit: NLUResult | None = None
    replacement: ReplacementContext | None = None
    profile: UserProfile = Field(default_factory=UserProfile)
    history: list[Message] = Field(default_factory=list)
    last_question: str | None = None
    last_answer: str | None = None
    active_task: Intent | None = None
    pending_slot: str | None = None
    awaiting_confirmation: Literal["reset", "replace"] | None = None
    clarifications: list[str] = Field(default_factory=list)
    choices: list[int] = Field(default_factory=list)
    last_day: Weekday | None = None
    last_exercise: str | None = None
    pending_query: Literal["day", "exercise", "technique"] | None = None
    last_lookup: Literal["catalog", "technique"] | None = None
    plan: WorkoutPlan | None = None
    alternatives: dict[str, list[tuple[str, float]]] = Field(default_factory=dict)
    safety_blocked: bool = False
    previous_profile: UserProfile | None = None  # perfil que corresponde ao plano atual
