"""Modelos do plano de treino (preenchidos pelo planeador na Fase 2)."""
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import Field, model_validator

from src.models.exercise import StrictModel
from src.models.user_profile import Split, Weekday


class ScoreBreakdown(StrictModel):
    """Componentes normalizadas entre 0 e 1 e respetiva soma ponderada."""
    components: dict[str, float]
    total: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def check_range(self):
        if any(not 0 <= v <= 1 for v in self.components.values()):
            raise ValueError("as componentes têm de estar entre 0 e 1")
        return self


class PlannedExercise(StrictModel):
    exercise_id: str
    sets: int = Field(ge=1, le=10)
    reps_min: int | None = Field(default=None, ge=1)
    reps_max: int | None = Field(default=None, ge=1)
    duration_seconds: int | None = Field(default=None, ge=1)
    rest_seconds: int = Field(ge=0, le=600)
    score: ScoreBreakdown | None = None

    @model_validator(mode="after")
    def reps_or_duration(self):
        has_reps = self.reps_min is not None and self.reps_max is not None
        partial = (self.reps_min is None) != (self.reps_max is None)
        if partial or has_reps == (self.duration_seconds is not None):
            raise ValueError("indicar um intervalo de repetições ou uma duração (só um)")
        if has_reps and self.reps_min > self.reps_max:
            raise ValueError("reps_min não pode exceder reps_max")
        return self


class WorkoutSession(StrictModel):
    day: Weekday | None = None
    focus: str
    warmup_seconds: int = Field(default=300, ge=0)
    duration_limit_minutes: int | None = Field(default=None, ge=15, le=180)
    # Exceções locais propostas numa cópia e aplicadas apenas após confirmação.
    approved_extension_minutes: int | None = Field(default=None, ge=15, le=180)
    extra_slot: bool = False
    exercises: list[PlannedExercise]
    estimated_duration_seconds: int = Field(ge=0)

    def time_limit(self, profile) -> int:
        return self.approved_extension_minutes or min(
            profile.session_duration_minutes, self.duration_limit_minutes or 180)


class WorkoutPlan(StrictModel):
    plan_id: str = Field(default_factory=lambda: uuid4().hex)
    user_id: str
    version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    split: Split
    split_reasons: list[str] = Field(default_factory=list)
    seed: int = 0
    sessions: list[WorkoutSession] = Field(min_length=1, max_length=6)

    def week(self) -> list[tuple[Weekday, WorkoutSession | None]]:
        """Os sete dias, de segunda a domingo. None = dia de descanso."""
        by_day = {session.day: session for session in self.sessions}
        return [(day, by_day.get(day)) for day in Weekday]
