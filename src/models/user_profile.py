"""Perfil do utilizador. Todos os identificadores são independentes do idioma."""
from enum import StrEnum
from uuid import uuid4

from pydantic import Field, field_validator, model_validator

from src.models.exercise import Equipment, Level, Location, MuscleGroup, StrictModel


class TrainingGoal(StrEnum):
    HYPERTROPHY = "hypertrophy"
    STRENGTH = "strength"
    MUSCULAR_ENDURANCE = "muscular_endurance"
    GENERAL_FITNESS = "general_fitness"
    WEIGHT_LOSS = "weight_loss"


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class Language(StrEnum):
    PT_PT = "pt-PT"
    EN = "en"
    ES = "es"


class Split(StrEnum):
    FULL_BODY = "full_body"
    UPPER_LOWER = "upper_lower"
    PUSH_PULL_LEGS = "push_pull_legs"
    HYBRID = "hybrid"


class UserProfile(StrictModel):
    """Perfil possivelmente incompleto: é preenchido ao longo da conversa.

    Em `available_equipment`, None significa "não indicado" e [] "nenhum".
    """

    user_id: str = Field(default_factory=lambda: uuid4().hex)
    name: str | None = Field(default=None, max_length=50)
    preferred_language: Language = Language.PT_PT
    training_goal: TrainingGoal | None = None
    experience_level: Level | None = None
    sessions_per_week: int | None = Field(default=None, ge=1, le=6)
    available_days: list[Weekday] = Field(default_factory=list)
    session_duration_minutes: int | None = Field(default=None, ge=15, le=180)
    cardio_minutes: int | None = Field(default=None, ge=1, le=180)
    training_location: Location | None = None
    available_equipment: list[Equipment] | None = None
    preferred_exercises: list[str] = Field(default_factory=list)
    excluded_exercises: list[str] = Field(default_factory=list)  # restrição obrigatória
    priority_muscle_groups: list[MuscleGroup] = Field(default_factory=list)
    training_preferences: list[str] = Field(default_factory=list)
    preferred_split: Split | None = None
    current_plan_id: str | None = None

    @field_validator("available_days", "available_equipment", "preferred_exercises",
                     "excluded_exercises", "priority_muscle_groups",
                     "training_preferences")
    @classmethod
    def remove_duplicates(cls, value):
        return None if value is None else list(dict.fromkeys(value))

    @model_validator(mode="after")
    def check_consistency(self) -> "UserProfile":
        if self.available_days and self.sessions_per_week:
            if len(self.available_days) < self.sessions_per_week:
                raise ValueError("há menos dias disponíveis do que sessões pedidas")
        if set(self.preferred_exercises) & set(self.excluded_exercises):
            raise ValueError("um exercício não pode ser preferido e excluído")
        if self.training_location == Location.HOME_NO_EQUIPMENT and self.available_equipment:
            raise ValueError("'casa sem equipamento' é incompatível com equipamento disponível")
        return self

    @property
    def effective_sessions(self) -> int | None:
        if self.sessions_per_week:
            return self.sessions_per_week
        count = len(self.available_days)
        return count if 1 <= count <= 6 else None

    def effective_equipment(self) -> set[Equipment]:
        """Equipamento a considerar nas restrições obrigatórias."""
        if self.available_equipment is not None:
            return set(self.available_equipment)
        # Um ginásio completo tem tudo; nos restantes locais nada é presumido.
        return set(Equipment) if self.training_location == Location.FULL_GYM else set()

    def missing_fields(self) -> list[str]:
        """Campos obrigatórios em falta, pela ordem em que devem ser perguntados."""
        missing = []
        if self.training_goal is None:
            missing.append("training_goal")
        if self.experience_level is None:
            missing.append("experience_level")
        if self.effective_sessions is None:
            missing.append("sessions_per_week")
        if self.session_duration_minutes is None:
            missing.append("session_duration_minutes")
        if self.training_location is None:
            missing.append("training_location")
        elif (self.training_location == Location.HOME_EQUIPMENT
              and not self.available_equipment):
            missing.append("available_equipment")
        return missing

    @property
    def is_complete(self) -> bool:
        return not self.missing_fields()
