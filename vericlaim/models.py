"""Typed contracts exchanged by the specialists, the store and the arbitrator."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .errors import ErrorState


class DecisionType(str, Enum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class Route(str, Enum):
    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class FraudRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"


class ConsistencyStatus(str, Enum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class CoverageStatus(str, Enum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNKNOWN = "unknown"


class AgentStatus(str, Enum):
    OK = "ok"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class AttachmentRef(BaseModel):
    path: str
    resolved_path: str
    media_type: Literal["image", "pdf", "text", "audio", "unsupported"]
    exists: bool
    size_bytes: int | None = None
    sha256: str | None = None
    declared_type: str | None = None
    error: str | None = None


class Policy(BaseModel):
    policy_id: str
    product: str = "auto"
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float = Field(default=0.0, ge=0)
    source_ref: str = ""
    confidence: float = Field(default=1.0, ge=0, le=1)

    def effective_on(self, on: date) -> bool | None:
        if self.effective_from is None and self.effective_to is None:
            return None
        if self.effective_from is not None and on < self.effective_from:
            return False
        if self.effective_to is not None and on > self.effective_to:
            return False
        return True


class NormalizedClaim(BaseModel):
    claim_id: str
    policy_id: str | None = None
    policy: Policy | None = None
    incident_date: date | None = None
    incident_type: str = "unknown"
    description: str = ""
    estimated_amount_eur: float | None = None
    declared_at: datetime | None = None
    reported_by: str | None = None
    attachments: list[AttachmentRef] = Field(default_factory=list)
    source_dataset: str = ""
    source_file: str = ""
    contract_path: str | None = None
    validation_errors: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not self.validation_errors


class Evidence(BaseModel):
    """One atomic, auditable conclusion produced by exactly one specialist."""

    model_config = ConfigDict(extra="allow")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: Literal["form", "image", "pdf", "audio", "contract"]
    source_ref: str = Field(min_length=1)
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    agent: str = "unknown"

    @field_validator("attributes")
    @classmethod
    def _json_safe(cls, value: dict[str, Any]) -> dict[str, Any]:
        def clean(item: Any) -> Any:
            if isinstance(item, dict):
                return {str(k): clean(v) for k, v in item.items()}
            if isinstance(item, (list, tuple)):
                return [clean(v) for v in item]
            if isinstance(item, (date, datetime)):
                return item.isoformat()
            if isinstance(item, (str, int, float, bool)) or item is None:
                return item
            return str(item)

        return {str(k): clean(v) for k, v in value.items()}


class FraudSignalDetail(BaseModel):
    code: str
    label: str
    weight: float = Field(ge=0, le=1)
    severity: Literal["low", "medium", "high"]
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str


class FraudAssessment(BaseModel):
    model_config = ConfigDict(extra="allow")

    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)
    details: list[FraudSignalDetail] = Field(default_factory=list)
    risk: FraudRisk = FraudRisk.LOW
    review_threshold: float = 0.65
    method: str = "weighted-noisy-or"


class ConsistencyIssue(BaseModel):
    code: str
    message: str
    severity: Literal["low", "medium", "high"]
    material: bool = False
    evidence_ids: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: ConsistencyStatus = ConsistencyStatus.CONSISTENT
    issues: list[str] = Field(default_factory=list)
    details: list[ConsistencyIssue] = Field(default_factory=list)


class Clause(BaseModel):
    clause_id: str = Field(min_length=1)
    title: str = ""
    text: str
    order: int = 0


class ContractView(BaseModel):
    source_ref: str
    contract_sha256: str
    clauses: list[Clause] = Field(default_factory=list)
    relevant_clause_ids: list[str] = Field(default_factory=list)
    retrieval_method: str = "bm25-section-aware"


class CoverageAssessment(BaseModel):
    status: CoverageStatus = CoverageStatus.UNKNOWN
    reason_code: str = "unknown"
    rationale: str = ""
    matched_coverage: str | None = None
    excluded: bool = False
    exclusion_reason: str | None = None
    clause_ids: list[str] = Field(default_factory=list)
    effective_date_ok: bool | None = None
    confidence: float = Field(default=0.5, ge=0, le=1)


class ExtractionField(BaseModel):
    field: str
    value: str
    confidence: float = Field(ge=0, le=1)
    source_ref: str
    evidence_id: str
    normalized: str | float | None = None


class ExtractionSummary(BaseModel):
    fields: list[ExtractionField] = Field(default_factory=list)
    missing_critical: list[str] = Field(default_factory=list)
    documents_analyzed: int = 0
    images_analyzed: int = 0


class AgentRun(BaseModel):
    agent: str
    status: AgentStatus = AgentStatus.OK
    duration_ms: float = 0.0
    evidence_count: int = 0
    detail: str = ""
    error_state: str | None = None


class EvidenceStore(BaseModel):
    """The only artefact the arbitrator is allowed to read."""

    model_config = ConfigDict(extra="allow")

    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment = Field(default_factory=lambda: FraudAssessment(score=0.0))
    consistency: Consistency = Field(default_factory=Consistency)
    policy: Policy | None = None
    coverage: CoverageAssessment | None = None
    contract: ContractView | None = None
    extraction: ExtractionSummary = Field(default_factory=ExtractionSummary)
    agent_runs: list[AgentRun] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    schema_version: str = "1.1"

    def evidence_map(self) -> dict[str, Evidence]:
        return {item.evidence_id: item for item in self.evidences}

    def clause_map(self) -> dict[str, Clause]:
        if not self.contract:
            return {}
        return {item.clause_id: item for item in self.contract.clauses}

    def citation_ids(self) -> set[str]:
        return set(self.evidence_map()) | set(self.clause_map())

    def evidence_ids_for_source(self, source_type: str) -> list[str]:
        return [item.evidence_id for item in self.evidences if item.source_type == source_type]


class CitationCheck(BaseModel):
    citation: str
    kind: Literal["evidence", "clause"]
    exists: bool
    supports: bool
    detail: str = ""


class DecisionOutput(BaseModel):
    claim_id: str
    decision: DecisionType
    route: Route
    fraud_score: float = Field(ge=0, le=1)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    evidence_citations: list[str] = Field(default_factory=list)
    clause_citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool = False
    explanation: str = ""
    coverage_rationale: str = ""
    error_state: ErrorState | None = None
    errors: list[str] = Field(default_factory=list)

    @field_validator("citations")
    @classmethod
    def _unique_citations(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class TraceEvent(BaseModel):
    step: str
    agent: str = "coordinator"
    status: str = "ok"
    duration_ms: float = 0.0
    detail: str = ""
    error_state: str | None = None


class RunMetrics(BaseModel):
    total_latency_ms: float = 0.0
    agent_latency_ms: dict[str, float] = Field(default_factory=dict)
    estimated_cost_eur: float = 0.0
    llm_calls: int = 0
    external_calls: int = 0
    evidence_count: int = 0
    clause_count: int = 0
    citation_count: int = 0
    schema_valid: bool = True
    pipeline_version: str = "1.0.0"


class ReviewRecord(BaseModel):
    reviewer: str
    decision: DecisionType
    notes: str = ""
    reviewed_at: datetime
    previous_route: Route | None = None
    final_amount_eur: float | None = None


class DecisionBundle(DecisionOutput):
    decision_id: str
    generated_at: datetime
    dataset: str = ""
    evidence_store: EvidenceStore
    trace: list[TraceEvent] = Field(default_factory=list)
    letter: str = ""
    metrics: RunMetrics = Field(default_factory=RunMetrics)
    citation_checks: list[CitationCheck] = Field(default_factory=list)
    review: ReviewRecord | None = None


class CaseExpectation(BaseModel):
    claim_id: str
    coverage_decision: DecisionType
    route: Route
    fraud_risk: FraudRisk | None = None
    required_citations: list[str] = Field(default_factory=list)
    error_state: str | None = None
    notes: str = ""


class CaseResult(BaseModel):
    claim_id: str
    expected: CaseExpectation
    predicted_decision: DecisionType
    predicted_route: Route
    fraud_score: float
    predicted_fraud_risk: FraudRisk
    correct_decision: bool
    correct_route: bool
    correct_fraud: bool
    required_citations_found: bool
    citations_valid: bool
    needs_human_review: bool
    latency_ms: float
    error_state: str | None = None


class EvaluationReport(BaseModel):
    generated_at: datetime
    dataset: str
    case_count: int
    metrics: dict[str, Any]
    confusion_matrix: dict[str, dict[str, int]] = Field(default_factory=dict)
    fraud_confusion_matrix: dict[str, dict[str, int]] = Field(default_factory=dict)
    cases: list[CaseResult] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
