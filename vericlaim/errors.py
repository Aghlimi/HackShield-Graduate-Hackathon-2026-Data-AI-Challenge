"""Typed errors and the stable error-state vocabulary of the pipeline."""

from __future__ import annotations

from enum import Enum


class ErrorState(str, Enum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"
    POLICY_NOT_FOUND = "policy_not_found"
    AGENT_FAILED = "agent_failed"


class VeriClaimError(Exception):
    """Base class for all expected VeriClaim failures."""

    def __init__(self, message: str, error_state: ErrorState = ErrorState.AGENT_FAILED) -> None:
        super().__init__(message)
        self.message = message
        self.error_state = error_state


class ClaimValidationError(VeriClaimError):
    def __init__(self, message: str) -> None:
        super().__init__(message, ErrorState.INVALID_INPUT)


class AgentError(VeriClaimError):
    """An agent failed in a way that must remain visible in the output."""


class ExtractionError(AgentError):
    def __init__(self, message: str) -> None:
        super().__init__(message, ErrorState.EXTRACTION_FAILED)


class LowQualityError(AgentError):
    def __init__(self, message: str) -> None:
        super().__init__(message, ErrorState.LOW_QUALITY)


class CitationValidationError(VeriClaimError):
    def __init__(self, message: str, missing: list[str] | None = None) -> None:
        super().__init__(message, ErrorState.CITATION_INVALID)
        self.missing = missing or []


class ContractError(VeriClaimError):
    def __init__(self, message: str) -> None:
        super().__init__(message, ErrorState.EXTRACTION_FAILED)
