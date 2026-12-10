"""Shared agent outcome type and timing helper."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from pydantic import BaseModel, Field

from ..models import AgentStatus, Evidence, ExtractionField


class AgentOutcome(BaseModel):
    agent: str
    status: AgentStatus = AgentStatus.OK
    evidences: list[Evidence] = Field(default_factory=list)
    fields: list[ExtractionField] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    detail: str = ""
    duration_ms: float = 0.0
    error_state: str | None = None


@contextmanager
def timed(outcome: AgentOutcome) -> Iterator[AgentOutcome]:
    started = time.perf_counter()
    try:
        yield outcome
    finally:
        outcome.duration_ms = round((time.perf_counter() - started) * 1000, 2)
