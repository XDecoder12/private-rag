"""Research-paper adapter for the shared chat endpoints."""
from app.corpus_adapters import ChatPipeline
from retrieval.research.pipeline import ResearchPipeline


def retrieve(query, top_k, mode):
    return ResearchPipeline().retrieve(query=query, top_k=top_k, mode=mode)


def ask(question, top_k):
    return ResearchPipeline().ask(question=question, top_k=top_k)


HARDCODED_PIPELINES = {"research": ChatPipeline(retrieve, ask)}
