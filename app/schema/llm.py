from typing import Literal

from pydantic import BaseModel, Field

from app.schema.evidence import EvidenceEntry


class LLMClassificationResult(BaseModel):
    role: Literal["economic_buyer", "champion", "decision_maker", "unknown"]
    confidence: float
    budget_authority_known: bool
    evidence_phrases: list[str]


class LLMSecondaryRoleResult(BaseModel):
    role: Literal["economic_buyer", "champion", "decision_maker", "none"]
    confidence: float
    budget_authority_known: bool
    evidence_phrases: list[str]


class LLMPresenceResultRaw(BaseModel):
    """Internal shape returned directly by the LLM call, before evidence_phrases are converted to EvidenceEntry objects."""
    state: Literal["present", "at_risk", "absent"]
    absence_patterns: list[str]
    confidence: float
    evidence_phrases: list[str]


class LLMPresenceResult(BaseModel):
    role: str
    state: Literal["present", "at_risk", "absent"]
    absence_patterns: list[str]
    confidence: float
    evidence: list[EvidenceEntry] = Field(min_length=1)
