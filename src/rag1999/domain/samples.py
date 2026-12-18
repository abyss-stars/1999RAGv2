from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    id: int
    speaker: str
    body: str
