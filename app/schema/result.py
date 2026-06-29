from datetime import datetime

from pydantic import BaseModel

from app.schema.key_player import KeyPlayer
from app.schema.llm import LLMPresenceResult
from app.schema.presence import PresenceFinding


class KPPResult(BaseModel):
    deal_id: str
    detector: str = "key_player_presence"
    generated_at: datetime
    model_version: str
    key_players: list[KeyPlayer]
    presence_findings: list[PresenceFinding]
    llm_presence_findings: list[LLMPresenceResult] = []
