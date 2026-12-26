"""Model factory - the ONE place that knows how to build the LLM client."""
from functools import lru_cache

from langchain_core.runnables import Runnable
from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.config import GROQ_MODEL

# Groq guarantees the output matches the JSON schema on these models.
_STRICT_SCHEMA_MODELS = {"openai/gpt-oss-120b", "openai/gpt-oss-20b"}


@lru_cache  # build the client once and reuse it, instead of per-call
def get_model(temperature: float = 0.0, model: str = GROQ_MODEL) -> ChatGroq:
    # gpt-oss models reason before answering. Triage is a short judgment, so
    # keep that brief: it costs both latency and tokens.
    effort = "low" if model in _STRICT_SCHEMA_MODELS else None
    return ChatGroq(model=model, temperature=temperature, reasoning_effort=effort)


def structured_model(
    schema: type[BaseModel], temperature: float = 0.0, model: str = GROQ_MODEL
) -> Runnable:
    """A model that returns `schema` instances, by the most reliable route it has."""
    llm = get_model(temperature, model)
    if model in _STRICT_SCHEMA_MODELS:
        return llm.with_structured_output(schema, method="json_schema", strict=True)
    return llm.with_structured_output(schema)
