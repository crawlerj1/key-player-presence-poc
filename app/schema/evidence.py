from datetime import datetime

from pydantic import BaseModel

from app.schema.enums import SourceSystemEnum


class EvidenceEntry(BaseModel):
    source_system: SourceSystemEnum
    event_ref: str
    timestamp: datetime
    summary: str
