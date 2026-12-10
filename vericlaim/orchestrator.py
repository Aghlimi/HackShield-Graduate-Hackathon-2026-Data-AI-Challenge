"""Deterministic coordinator for the VeriClaim claim-adjudication pipeline."""

from __future__ import annotations

import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from .agents import run_consistency, run_document_agent, run_form_agent, run_fraud_agent, run_vision_agent
from .agents.base import AgentOutcome
from .arbitrator import arbitrate
from .citations import build_checks, safe_clause_ids, safe_evidence_ids, validate_decision
from .contract import ContractIndex, assess_coverage
from .data import REPO_ROOT, Dataset, load_history
from .errors import CitationValidationError, ContractError, ErrorState
from .letter import generate_letter
from .models import (
    AgentRun,
    AgentStatus,
    ConsistencyIssue,
    ConsistencyStatus,
    DecisionBundle,
    DecisionType,
    Evidence,
    EvidenceStore,
    FraudAssessment,
    Route,
    RunMetrics,
    TraceEvent,
)
from .utils import unique_preserving_order


class Orchestrator:
    """Coordinates specialists, audit and arbitration.

    The coordinator is code: it decides which steps run, how failures are
    represented and when a human review is mandatory. No model chooses the
    control flow.
    """

    def __init__(
        self,
        contract_path: str | Path | None = None,
        history_path: str | Path | None = None,
        output_dir: str | Path | None = None,
    ) -> None:
        self.contract_path = Path(contract_path) if contract_path else None
        self.history_path = Path(history_path) if history_path else None
        self.output_dir = Path(output_dir) if output_dir else REPO_ROOT / "results" / "decisions"
        self._contract_cache: dict[str, tuple[float, ContractIndex]] = {}

    def _contract(self, claim) -> ContractIndex | None:
        path = Path(claim.contract_path) if claim.contract_path else self.contract_path
        if path is None:
            return None
        key = str(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        cached = self._contract_cache.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        index = ContractIndex.from_path(path)
        self._contract_cache[key] = (mtime, index)
        return index

    def run(
        self,
        claim,
        history: list[dict[str, Any]] | None = None,
        persist: bool = True,
        fault_injection: str | None = None,
    ) -> DecisionBundle:
        started = time.perf_counter()
        trace: list[TraceEvent] = []
        ingest_started = time.perf_counter()
        history = history if history is not None else load_history(self.history_path)
        trace.append(
            TraceEvent(
                step="ingest",
                agent="coordinator",
                status="ok" if claim.is_valid else "error",
                duration_ms=round((time.perf_counter() - ingest_started) * 1000, 2),
                detail=(
                    f"{len(claim.attachments)} attachment(s), policy={claim.policy_id}, "
                    f"errors={claim.validation_errors}, warnings={claim.validation_warnings}"
                ),
                error_state="invalid_input" if claim.validation_errors else None,
            )
        )

        outcomes: dict[str, AgentOutcome] = {}
        agents_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {
                "form": pool.submit(run_form_agent, claim),
                "documents": pool.submit(run_document_agent, claim),
                "vision": pool.submit(run_vision_agent, claim),
            }
            for name in ("form", "documents", "vision"):
                try:
                    outcomes[name] = futures[name].result()
                except Exception as exc:  # pragma: no cover - defensive
                    outcomes[name] = AgentOutcome(
                        agent=name,
                        status=AgentStatus.FAILED,
                        errors=[f"{name}_agent_crashed:{exc}"],
                        error_state="agent_failed",
                    )
        agents_wall_ms = round((time.perf_counter() - agents_started) * 1000, 2)

        contract_started = time.perf_counter()
        contract_index: ContractIndex | None = None
        contract_error = ""
        try:
            contract_index = self._contract(claim)
            if contract_index is None:
                contract_error = "contract_not_found"
        except ContractError as exc:
            contract_error = str(exc)
        contract_ms = round((time.perf_counter() - contract_started) * 1000, 2)

        coverage = None
        contract_view = None
        contract_evidence: Evidence | None = None
        if contract_index is not None:
            coverage = assess_coverage(claim, contract_index)
            relevant = contract_index.relevant_clause_ids(claim, coverage)
            contract_view = contract_index.view(relevant)
            clause_text = "; ".join(
                f"{cid}: {contract_index.get(cid).title if contract_index.get(cid) else ''}"
                for cid in relevant
            )
            contract_evidence = Evidence(
                evidence_id="ev-contract-coverage-assessment",
                source_type="contract",
                source_ref=f"{contract_index.source_path.name}#{','.join(relevant)}",
                claim=(
                    f"Coverage assessment: {coverage.status.value} ({coverage.reason_code}). "
                    f"{coverage.rationale} Applicable clauses: {clause_text}."
                ),
                confidence=coverage.confidence,
                attributes={
                    "status": coverage.status.value,
                    "reason_code": coverage.reason_code,
                    "matched_coverage": coverage.matched_coverage,
                    "excluded": coverage.excluded,
                    "clause_ids": relevant,
                    "contract_sha256": contract_index.contract_sha256,
                    "policy_id": claim.policy_id,
                },
                agent="contract",
            )
            outcomes["contract"] = AgentOutcome(
                agent="contract",
                status=AgentStatus.OK,
                evidences=[contract_evidence],
                detail=f"Retrieved clauses {relevant} for coverage reason '{coverage.reason_code}'.",
                duration_ms=contract_ms,
            )
        else:
            outcomes["contract"] = AgentOutcome(
                agent="contract",
                status=AgentStatus.FAILED,
                errors=[contract_error or "contract_unavailable"],
                detail="No contract available for clause retrieval.",
                error_state="extraction_failed",
                duration_ms=contract_ms,
            )

        for name in ("form", "documents", "vision", "contract"):
            outcome = outcomes[name]
            trace.append(
                TraceEvent(
                    step=f"agent.{name}",
                    agent=name,
                    status=outcome.status.value,
                    duration_ms=outcome.duration_ms,
                    detail=outcome.detail or "; ".join(outcome.errors[:3]),
                    error_state=outcome.error_state,
                )
            )

        evidences: list[Evidence] = []
        fields = []
        seen_ids: set[str] = set()
        duplicate_errors: list[str] = []
        for name in ("form", "documents", "vision", "contract"):
            for evidence in outcomes[name].evidences:
                if evidence.evidence_id in seen_ids:
                    duplicate_errors.append(f"duplicate_evidence_id:{evidence.evidence_id}")
                    continue
                seen_ids.add(evidence.evidence_id)
                evidences.append(evidence)
            fields.extend(outcomes[name].fields)

        input_errors = list(claim.validation_errors)
        for attachment in claim.attachments:
            if not attachment.exists:
                input_errors.append(f"missing_attachment:{attachment.path}")
            elif attachment.media_type == "unsupported":
                input_errors.append(f"unsupported_attachment_type:{attachment.path}")
        if contract_index is None:
            input_errors.append("contract_unavailable")
        input_errors.extend(duplicate_errors)
        input_errors = unique_preserving_order(input_errors)

        agent_errors = outcomes["documents"].errors + outcomes["vision"].errors
        consistency_started = time.perf_counter()
        consistency = run_consistency(
            claim,
            evidences,
            coverage if coverage is not None else _unknown_coverage(),
            agent_errors,
        )
        if claim.validation_errors:
            for error in claim.validation_errors:
                if not any(issue.code == error for issue in consistency.details):
                    consistency.details.append(
                        ConsistencyIssue(
                            code=error,
                            message=f"Input validation failed: {error}",
                            severity="high",
                            material=False,
                            evidence_ids=[],
                        )
                    )
            consistency.status = (
                ConsistencyStatus.INCONSISTENT
                if any(issue.material for issue in consistency.details)
                else ConsistencyStatus.AMBIGUOUS
            )
            consistency.issues = [f"{issue.code}: {issue.message}" for issue in consistency.details]
        consistency_ms = round((time.perf_counter() - consistency_started) * 1000, 2)
        trace.append(
            TraceEvent(
                step="consistency",
                agent="consistency",
                status=consistency.status.value,
                duration_ms=consistency_ms,
                detail="; ".join(consistency.issues[:4]) or "No contradiction detected.",
                error_state="needs_human_review" if consistency.status != ConsistencyStatus.CONSISTENT else None,
            )
        )

        fraud_started = time.perf_counter()
        fraud = run_fraud_agent(
            claim,
            evidences,
            coverage if coverage is not None else _unknown_coverage(),
            consistency,
            history,
        )
        fraud_ms = round((time.perf_counter() - fraud_started) * 1000, 2)
        trace.append(
            TraceEvent(
                step="fraud",
                agent="fraud",
                status="ok",
                duration_ms=fraud_ms,
                detail=(
                    f"score={fraud.score:.3f}, risk={fraud.risk.value}, "
                    f"{len(fraud.details)} signal(s)"
                ),
                error_state=None,
            )
        )

        extraction = _extraction_summary(
            fields,
            consistency,
            claim,
            image_count=sum(1 for evidence in evidences if evidence.source_type == "image"),
        )
        store = EvidenceStore(
            claim_id=claim.claim_id,
            evidences=evidences,
            fraud=fraud,
            consistency=consistency,
            policy=claim.policy,
            coverage=coverage,
            contract=contract_view,
            extraction=extraction,
            agent_runs=[
                AgentRun(
                    agent=name,
                    status=outcomes[name].status,
                    duration_ms=outcomes[name].duration_ms,
                    evidence_count=len(outcomes[name].evidences),
                    detail=outcomes[name].detail or "; ".join(outcomes[name].errors[:3]),
                    error_state=outcomes[name].error_state,
                )
                for name in ("form", "documents", "vision", "contract")
            ],
            errors=input_errors,
            warnings=list(claim.validation_warnings),
        )

        arbitration_started = time.perf_counter()
        decision = arbitrate(store, inject_invalid_citation=fault_injection == "invalid_citation")
        arbitration_ms = round((time.perf_counter() - arbitration_started) * 1000, 2)

        citation_started = time.perf_counter()
        checks = []
        try:
            checks = validate_decision(decision, store)
            trace.append(
                TraceEvent(
                    step="citation_validation",
                    agent="auditor",
                    status="ok",
                    duration_ms=round((time.perf_counter() - citation_started) * 1000, 2),
                    detail=f"{len(checks)} citation(s) validated against the EvidenceStore and contract.",
                )
            )
        except CitationValidationError as exc:
            trace.append(
                TraceEvent(
                    step="citation_validation",
                    agent="auditor",
                    status="rejected",
                    duration_ms=round((time.perf_counter() - citation_started) * 1000, 2),
                    detail=f"Output rejected: {exc.message}. Regenerating once with the strict arbitrator.",
                    error_state="citation_invalid",
                )
            )
            retry_started = time.perf_counter()
            try:
                decision = arbitrate(store, inject_invalid_citation=False)
                checks = validate_decision(decision, store)
                trace.append(
                    TraceEvent(
                        step="citation_validation.retry",
                        agent="auditor",
                        status="ok",
                        duration_ms=round((time.perf_counter() - retry_started) * 1000, 2),
                        detail="Regenerated output passed all citation checks.",
                    )
                )
            except CitationValidationError as retry_exc:
                safe_evidence = safe_evidence_ids(store)
                safe_clauses = safe_clause_ids(store)
                citations = unique_preserving_order(safe_evidence + safe_clauses)
                fallback = _citation_fallback_decision(store, citations, retry_exc.message)
                try:
                    checks = validate_decision(fallback, store)
                except CitationValidationError:
                    checks = build_checks(fallback, store)
                decision = fallback
                trace.append(
                    TraceEvent(
                        step="citation_validation.fallback",
                        agent="auditor",
                        status="fallback",
                        duration_ms=round((time.perf_counter() - retry_started) * 1000, 2),
                        detail=(
                            "Regeneration also failed; the system abstained to human review with "
                            f"error_state=citation_invalid. Missing={retry_exc.missing}"
                        ),
                        error_state="citation_invalid",
                    )
                )

        letter_started = time.perf_counter()
        letter = generate_letter(decision, store)
        letter_ms = round((time.perf_counter() - letter_started) * 1000, 2)
        trace.append(
            TraceEvent(
                step="letter",
                agent="letter",
                status="ok",
                duration_ms=letter_ms,
                detail="Settlement/review letter generated from the validated decision only.",
            )
        )

        total_ms = round((time.perf_counter() - started) * 1000, 2)
        metrics = RunMetrics(
            total_latency_ms=total_ms,
            agent_latency_ms={
                "form": outcomes["form"].duration_ms,
                "documents": outcomes["documents"].duration_ms,
                "vision": outcomes["vision"].duration_ms,
                "contract": contract_ms,
                "agents_wall": agents_wall_ms,
                "consistency": consistency_ms,
                "fraud": fraud_ms,
                "arbitration": arbitration_ms,
                "letter": letter_ms,
            },
            estimated_cost_eur=0.0,
            llm_calls=0,
            external_calls=0,
            evidence_count=len(evidences),
            clause_count=len(contract_view.clauses) if contract_view else 0,
            citation_count=len(decision.citations),
            schema_valid=True,
        )
        decision_id = _decision_id(claim.claim_id, decision, fraud)
        bundle = DecisionBundle(
            **decision.model_dump(),
            decision_id=decision_id,
            generated_at=datetime.now().astimezone(),
            dataset=claim.source_dataset,
            evidence_store=store,
            trace=trace,
            letter=letter,
            metrics=metrics,
            citation_checks=checks,
        )
        if persist:
            self.persist(bundle)
        return bundle

    def run_claim_id(self, dataset: Dataset, claim_id: str, **kwargs) -> DecisionBundle:
        claim = dataset.get_claim(claim_id)
        return self.run(claim, **kwargs)

    def persist(self, bundle: DecisionBundle) -> Path:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"{bundle.claim_id}.json"
        payload = bundle.model_dump(mode="json")
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        latest = self.output_dir / "latest.json"
        latest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return path


def _unknown_coverage():
    from .models import CoverageAssessment, CoverageStatus

    return CoverageAssessment(
        status=CoverageStatus.UNKNOWN,
        reason_code="coverage_unavailable",
        rationale="Coverage could not be assessed.",
        confidence=0.0,
    )


def _extraction_summary(fields, consistency, claim, image_count: int):
    from .models import ExtractionSummary

    missing = [
        issue.code
        for issue in consistency.details
        if issue.code in {
            "missing_repair_estimate",
            "missing_damage_image",
            "missing_declared_amount",
            "image_extraction_failed",
            "document_extraction_failed",
        }
    ]
    return ExtractionSummary(
        fields=fields,
        missing_critical=list(dict.fromkeys(missing)),
        documents_analyzed=sum(1 for attachment in claim.attachments if attachment.media_type in {"pdf", "text"} and attachment.exists),
        images_analyzed=image_count,
    )


def _decision_id(claim_id: str, decision, fraud: FraudAssessment) -> str:
    payload = f"{claim_id}|{decision.decision.value}|{decision.route.value}|{decision.fraud_score}|{','.join(decision.citations)}"
    return "dec-" + hashlib.sha256(payload.encode()).hexdigest()[:12]


def _citation_fallback_decision(store: EvidenceStore, citations: list[str], message: str):
    from .models import DecisionOutput

    return DecisionOutput(
        claim_id=store.claim_id,
        decision=DecisionType.UNDETERMINED,
        route=Route.HUMAN_REVIEW,
        fraud_score=store.fraud.score,
        fraud_signals=store.fraud.signals,
        eligible_amount_eur=None,
        citations=citations,
        evidence_citations=[cid for cid in citations if cid.startswith("ev-")],
        clause_citations=[cid for cid in citations if not cid.startswith("ev-")],
        confidence=0.0,
        needs_human_review=True,
        explanation=(
            "The arbitrator output was rejected because it contained invalid or unsupported citations. "
            f"The system abstained instead of presenting an unverifiable decision. Detail: {message}"
        ),
        coverage_rationale=store.coverage.rationale if store.coverage else "",
        error_state=ErrorState.CITATION_INVALID,
        errors=list(store.errors),
    )


def load_bundle(path: str | Path) -> DecisionBundle:
    return DecisionBundle.model_validate_json(Path(path).read_text(encoding="utf-8"))


def orchestrator_from_env() -> Orchestrator:
    return Orchestrator(
        contract_path=os.environ.get("VERICLAIM_CONTRACT"),
        history_path=os.environ.get("VERICLAIM_HISTORY"),
        output_dir=os.environ.get("VERICLAIM_OUTPUT_DIR"),
    )
