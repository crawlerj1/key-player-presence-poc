from pydantic import BaseModel, Field

from app.schema.enums import RoleEnum, RoleSourceEnum
from app.schema.evidence import EvidenceEntry


class KeyPlayer(BaseModel):
    role: RoleEnum
    contact_ref: str
    role_source: RoleSourceEnum
    confidence: float
    budget_authority_known: bool
    evidence: list[EvidenceEntry] = Field(min_length=1)
