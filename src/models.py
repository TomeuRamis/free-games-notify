from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class FreeGame:
    id: str
    namespace: str
    title: str
    url: str
    original_price: str
    start: datetime
    end: datetime
