"""Modelos da conversa e do resultado da compreensão de linguagem (NLU)."""
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from src.models.exercise import StrictModel
from src.models.user_profile import UserProfile, Weekday
from src.models.workout import WorkoutPlan


class Intent(StrEnum):
    GREET = "greet"
    CREATE_PLAN = "create_plan"
    PROVIDE_INFORMATION = "provide_information"
    SHOW_PLAN = "show_plan"
    SHOW_DAY = "show_day"
    MODIFY_PLAN = "modify_plan"
    CHANGE_GOAL = "change_goal"
    CHANGE_FREQUENCY = "change_frequency"
    CHANGE_DURATION = "change_duration"
    CHANGE_EQUIPMENT = "change_equipment"
    CHANGE_EXPERIENCE = "change_experience"
    CHANGE_AVAILABLE_DAYS = "change_available_days"
    REPLACE_EXERCISE = "replace_exercise"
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


class NLUResult(StrictModel):
    """Um campo ausente de `slot_updates` mantém-se; apagar exige `slot_removals`."""

    intents: list[Intent] = Field(min_length=1)
    slot_updates: dict[str, Any] = Field(default_factory=dict)
    slot_removals: list[str] = Field(default_factory=list)
    list_removals: dict[str, list[str]] = Field(default_factory=dict)  # itens a retirar de listas
    target_day: Weekday | None = None
    target_exercise: str | None = None
    requires_clarification: bool = False
    ambiguous_fields: list[str] = Field(default_factory=list)

    @field_validator("slot_updates", "slot_removals", "list_removals")
    @classmethod
    def only_editable_slots(cls, value):
        unknown = set(value) - EDITABLE_SLOTS
        if unknown:
            raise ValueError(f"campos desconhecidos ou protegidos: {sorted(unknown)}")
        return value

    @model_validator(mode="after")
    def no_contradictions(self):
        both = set(self.slot_updates) & set(self.slot_removals)
        if both:
            raise ValueError(f"campos atualizados e removidos em simultâneo: {sorted(both)}")
        return self


class Message(StrictModel):
    role: Literal["user", "assistant"]
    content: str


class ConversationState(StrictModel):
    profile: UserProfile = Field(default_factory=UserProfile)
    history: list[Message] = Field(default_factory=list)
    active_task: Intent | None = None
    pending_slot: str | None = None
    awaiting_confirmation: str | None = None
    plan: WorkoutPlan | None = None
    alternatives: dict[str, list[tuple[str, float]]] = Field(default_factory=dict)
    safety_blocked: bool = False
    previous_profile: UserProfile | None = None  # perfil que corresponde ao plano atual
