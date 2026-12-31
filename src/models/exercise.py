"""Modelos e vocabulários controlados dos exercícios."""
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MuscleGroup(StrEnum):
    CHEST = "chest"
    UPPER_BACK = "upper_back"
    LATS = "lats"
    LOWER_BACK = "lower_back"
    FRONT_DELTS = "front_delts"
    SIDE_DELTS = "side_delts"
    REAR_DELTS = "rear_delts"
    BICEPS = "biceps"
    TRICEPS = "triceps"
    FOREARMS = "forearms"
    ABS = "abs"
    OBLIQUES = "obliques"
    GLUTES = "glutes"
    QUADS = "quads"
    HAMSTRINGS = "hamstrings"
    CALVES = "calves"
    ADDUCTORS = "adductors"
    ABDUCTORS = "abductors"
    CARDIOVASCULAR = "cardiovascular"


class MovementPattern(StrEnum):
    HORIZONTAL_PUSH = "horizontal_push"
    VERTICAL_PUSH = "vertical_push"
    HORIZONTAL_PULL = "horizontal_pull"
    VERTICAL_PULL = "vertical_pull"
    SQUAT = "squat"
    HIP_HINGE = "hip_hinge"
    LUNGE = "lunge"
    CORE = "core"
    ISOLATION = "isolation"
    CARDIO = "cardio"


class Equipment(StrEnum):
    DUMBBELLS = "dumbbells"
    BARBELL = "barbell"
    BENCH = "bench"
    RACK = "rack"
    PULL_UP_BAR = "pull_up_bar"
    DIP_BARS = "dip_bars"
    RESISTANCE_BANDS = "resistance_bands"
    KETTLEBELL = "kettlebell"
    CABLE_MACHINE = "cable_machine"
    CHEST_PRESS_MACHINE = "chest_press_machine"
    SHOULDER_PRESS_MACHINE = "shoulder_press_machine"
    PEC_DECK_MACHINE = "pec_deck_machine"
    LAT_PULLDOWN_MACHINE = "lat_pulldown_machine"
    ROW_MACHINE = "row_machine"
    LEG_PRESS_MACHINE = "leg_press_machine"
    LEG_EXTENSION_MACHINE = "leg_extension_machine"
    LEG_CURL_MACHINE = "leg_curl_machine"
    HIP_ABDUCTION_MACHINE = "hip_abduction_machine"
    HIP_ADDUCTION_MACHINE = "hip_adduction_machine"
    CALF_RAISE_MACHINE = "calf_raise_machine"
    TREADMILL = "treadmill"
    STATIONARY_BIKE = "stationary_bike"
    STAIR_CLIMBER = "stair_climber"
    ELLIPTICAL = "elliptical"
    NORDIC_ANCHOR = "nordic_anchor"


class Location(StrEnum):
    FULL_GYM = "full_gym"
    HOME_EQUIPMENT = "home_equipment"
    HOME_NO_EQUIPMENT = "home_no_equipment"
    OUTDOOR = "outdoor"


class Level(StrEnum):
    """Serve para a dificuldade do exercício e a experiência do utilizador."""
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"

    @property
    def rank(self) -> int:
        return list(Level).index(self)


class ExerciseType(StrEnum):
    STRENGTH = "strength"
    ISOMETRIC = "isometric"
    PLYOMETRIC = "plyometric"
    CARDIO = "cardio"


class Mechanics(StrEnum):
    COMPOUND = "compound"
    ISOLATION = "isolation"


class Laterality(StrEnum):
    BILATERAL = "bilateral"
    UNILATERAL = "unilateral"  # inclui execução alternada


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=False)


class LocalizedName(StrictModel):
    pt_PT: str = Field(min_length=1)
    en: str = Field(min_length=1)
    es: str = Field(min_length=1)


class Exercise(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9]+(_[a-z0-9]+)*$")
    name: LocalizedName
    aliases: list[str]
    primary_muscle: MuscleGroup
    secondary_muscles: list[MuscleGroup]
    movement_pattern: MovementPattern
    # OU de conjuntos E: basta satisfazer uma opção por completo. [[]] = peso corporal.
    equipment_options: list[list[Equipment]] = Field(min_length=1)
    difficulty: Level
    exercise_type: ExerciseType
    mechanics: Mechanics
    laterality: Laterality
    compatible_locations: list[Location] = Field(min_length=1)
    instructions_pt: str = Field(min_length=1)
    common_mistakes_pt: list[str] = Field(min_length=1)
    alternatives: list[str]
    # Heurísticas computacionais. None = exercício medido por tempo e não por repetições.
    seconds_per_rep: float | None = Field(default=None, gt=0, le=15)
    setup_seconds: int = Field(ge=0, le=600)
    source: str | None = None
    review_status: str = Field(pattern=r"^(pending_review|reviewed)$")

    @property
    def is_timed(self) -> bool:
        return self.seconds_per_rep is None

    def is_performable_with(self, available: set[Equipment]) -> bool:
        return any(set(option) <= available for option in self.equipment_options)

    @model_validator(mode="after")
    def check_consistency(self) -> "Exercise":
        for values in (self.secondary_muscles, self.compatible_locations, self.alternatives,
                       *self.equipment_options):
            if len(values) != len(set(values)):
                raise ValueError("valores repetidos no exercício")
        if len(set(map(frozenset, self.equipment_options))) != len(self.equipment_options):
            raise ValueError("opções de equipamento equivalentes")
        if Location.HOME_NO_EQUIPMENT in self.compatible_locations and not self.is_performable_with(set()):
            raise ValueError("exige equipamento em casa sem equipamento")
        if any(not s.strip() for s in (*self.name.model_dump().values(), *self.aliases,
                                      self.instructions_pt, *self.common_mistakes_pt)):
            raise ValueError("texto em branco no catálogo")
        if (self.exercise_type == "cardio") != (self.movement_pattern == "cardio") or (
                (self.exercise_type == "cardio") != (self.primary_muscle == "cardiovascular")):
            raise ValueError("tipo, padrão e grupo cardiovascular incoerentes")
        if self.exercise_type in ("cardio", "isometric") and not self.is_timed:
            raise ValueError("cardio e isometria exigem duração")
        if self.primary_muscle in self.secondary_muscles:
            raise ValueError("o músculo principal não pode ser também secundário")
        if self.review_status == "reviewed" and not (self.source or "").strip():
            raise ValueError("um exercício revisto tem de indicar a fonte")
        return self
