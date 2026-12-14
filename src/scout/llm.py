"""LLM wiring for Gemini, plus a small retry wrapper for structured output.

Everything that talks to the model goes through here so the prompts and the
failure handling live in one place.
"""

from __future__ import annotations

from typing import Type, TypeVar

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from .config import load_settings

T = TypeVar("T", bound=BaseModel)


def build_llm(temperature: float = 0.2) -> ChatGoogleGenerativeAI:
    """One place to construct the chat model. Low temperature because this is an
    extraction/analysis task, not creative writing."""
    settings = load_settings()
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.google_api_key,
        temperature=temperature,
        # Fail fast: the client otherwise retries 6x with exponential backoff and
        # no timeout, so a rate limit blocks for minutes. Bound both so the error
        # surfaces to the user instead of the server appearing to hang.
        timeout=60,
        max_retries=2,
    )


def structured_call(
    llm: ChatGoogleGenerativeAI,
    schema: Type[T],
    system: str,
    user: str,
    attempts: int = 2,
) -> T:
    """Ask the model for an instance of `schema`, retrying once on malformed
    output. with_structured_output already coerces to the Pydantic model; the
    retry covers the case where the model returns something unparseable.

    Raises the last error if every attempt fails, so callers can fall back.
    """
    bound = llm.with_structured_output(schema)
    messages = [("system", system), ("human", user)]
    last_err: Exception | None = None
    for _ in range(attempts):
        try:
            result = bound.invoke(messages)
            if result is None:
                raise ValueError(f"Model returned None for schema {schema.__name__}")
            return result
        except (ValidationError, ValueError, TypeError) as err:
            last_err = err
            # On the retry, nudge the model to return valid data only.
            messages = [
                ("system", system + "\n\nReturn ONLY data matching the schema."),
                ("human", user),
            ]
    raise last_err  # type: ignore[misc]
