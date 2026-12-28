"""Contract for independently contributed corpus adapters."""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class ChatPipeline:
    retrieve: Callable
    ask: Callable
    answer_top_k: int = 5
