from datetime import datetime

from pydantic import BaseModel, Field

from app.schema.enums import AbsencePatternEnum, RoleEnum, StateEnum
from app.schema.evidence import EvidenceEntry


class PresenceFinding(BaseModel):
    role: RoleEnum
    state: StateEnum
    absence_patterns: list[AbsencePatternEnum]
    confidence: float
    evidence: list[EvidenceEntry] = Field(min_length=1)


class AbsenceCheckResult(BaseModel):
    contact_ref: str | None
    absent_entirely: bool
    invited_never_joins: bool
    engagement_declining: bool
    last_touch_decayed: bool
    last_touch_date: datetime | None
    speaking_time_trend: list[float]
    evidence_refs: list[EvidenceEntry]
