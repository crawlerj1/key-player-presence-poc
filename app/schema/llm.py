from typing import Literal

from pydantic import BaseModel


class LLMClassificationResult(BaseModel):
    role: Literal["economic_buyer", "champion", "decision_maker", "unknown"]
    confidence: float
    budget_authority_known: bool
    evidence_phrases: list[str]
