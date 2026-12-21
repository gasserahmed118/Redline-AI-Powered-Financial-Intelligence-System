from dataclasses import dataclass
from typing import Generic, TypeVar
T = TypeVar("T")
@dataclass(frozen=True)
class Tainted(Generic[T]):
    value: T
    source: str
    tainted: bool = True
    def map(self, fn):
        return Tainted(fn(self.value), source=self.source, tainted=self.tainted)
def is_tainted(value: object) -> bool:
    return isinstance(value, Tainted) and value.tainted
