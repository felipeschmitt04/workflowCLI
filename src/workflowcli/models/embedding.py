from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class EmbeddingInfo:
    task_id: int
    id: int | None
    model: str | None
    dimensions: int | None
    generated_at: datetime | None
    source: str | None
    current: bool
