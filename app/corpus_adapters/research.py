"""Registration slot for the team's hardcoded research-paper pipeline."""

from app.corpus_adapters import ChatPipeline

HARDCODED_PIPELINES: dict[str, ChatPipeline] = {}
