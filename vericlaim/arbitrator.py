"""Blind arbitrator.

Contract: this module receives *only* an :class:`EvidenceStore`. It never opens
a claim file, an image, a PDF or a contract from disk, and it does not import
the data/loader module. The minimal blind test therefore deletes the raw claim
folder and still obtains the same decision from a serialized store.

The arbitrator is deterministic code, not an LLM. An LLM adapter can replace
`arbitrate` behind the same typed interface, but the default path is auditable.
"""

from __future__ import annotations

from .errors import ErrorState
from .models import (
    ConsistencyStatus,
    CoverageStatus,
    DecisionOutput,
    DecisionType,
    EvidenceStore,
    FraudRisk,
    Route,
)
from .utils import money


def _existing(store: EvidenceStore, ids: list[str]) -> list[str]:
    allowed = store.citation_ids()
    return [item for item in dict.fromkeys(ids) if item in allowed]


def _clause_ids_for(store: EvidenceStore, reason: str) -> list[str]:
    if not store.contract:
        return []
    clauses = store.contract.clauses
    relevant = list(store.contract.relevant_clause_ids)
    text = {clause.clause_id: f"{clause.title} {clause.text}".lower() for clause in clauses}

    def find(*terms: str) -> list[str]:
        found = [cid for cid, body in text.items() if any(term in body for term in terms)]
        return found

    if reason == "covered":
        ids = relevant or find("is covered", "collision damage")
        ids += find("deductible", "franchise", "excess")
    elif reason == "not_covered":
        ids = find("excluded", "exclusion", "mechanical failure", "not covered")
        if not ids:
            ids = relevant or find("is covered", "policy")
    elif reason == "missing_evidence":
        ids = find("reasonable evidence", "evidence requirement", "missing evidence", "human review")
        ids += find("is covered")
    elif reason == "fraud_review":
        ids = find("is covered")
        ids += find("fraud review", "fraud signal")
    else:
        ids = relevant or find("is covered", "policy")
    return list(dict.fromkeys(ids))[:4]


def _evidence_ids(store: EvidenceStore, include_images: bool = True, include_documents: bool = True) -> list[str]:
    preferred = [
        "ev-form-incident-date",
        "ev-form-incident-type",
        "ev-form-description",
        "ev-form-amount",
        "ev-form-policy-reference",
        "ev-contract-coverage-assessment",
    ]
    ids = [item for item in preferred if item in store.evidence_map()]
    if include_documents:
        ids += [
            evidence.evidence_id
            for evidence in store.evidences
            if evidence.source_type == "pdf"
            and (
                "amount_eur" in evidence.attributes
                or "document_date" in evidence.attributes
                or "reference" in evidence.attributes
            )
        ]
    if include_images:
        ids += [evidence.evidence_id for evidence in store.evidences if evidence.source_type == "image"]
    return list(dict.fromkeys(ids))


def _document_amount(store: EvidenceStore) -> float | None:
    for evidence in store.evidences:
        if evidence.source_type == "pdf" and "amount_eur" in evidence.attributes:
            try:
                return float(evidence.attributes["amount_eur"])
            except (TypeError, ValueError):
                continue
    return None


def _hold_decision(
    store: EvidenceStore,
    reason: str,
    route: Route,
    explanation: str,
    confidence: float,
    error_state: ErrorState,
    clause_ids: list[str],
    evidence_ids: list[str],
) -> DecisionOutput:
    citations = _existing(store, evidence_ids + clause_ids)
    return DecisionOutput(
        claim_id=store.claim_id,
        decision=DecisionType.UNDETERMINED,
        route=route,
        fraud_score=store.fraud.score,
        fraud_signals=store.fraud.signals,
        eligible_amount_eur=None,
        citations=citations,
        evidence_citations=_existing(store, evidence_ids),
        clause_citations=_existing(store, clause_ids),
        confidence=confidence,
        needs_human_review=True,
        explanation=explanation,
        coverage_rationale=store.coverage.rationale if store.coverage else "Coverage could not be assessed.",
        error_state=error_state,
        errors=list(store.errors),
    )


def arbitrate(store: EvidenceStore, inject_invalid_citation: bool = False) -> DecisionOutput:
    coverage = store.coverage
    if coverage is None:
        clause_ids = _clause_ids_for(store, "unknown")
        return _hold_decision(
            store,
            reason="coverage_missing",
            route=Route.HUMAN_REVIEW,
            explanation=(
                "Coverage could not be established because the policy/contract assessment is missing. "
                "The file is routed to a human without a payment decision."
            ),
            confidence=0.2,
            error_state=ErrorState.NEEDS_HUMAN_REVIEW,
            clause_ids=clause_ids,
            evidence_ids=_evidence_ids(store),
        )

    if store.errors:
        clause_ids = _clause_ids_for(store, "unknown")
        return _hold_decision(
            store,
            reason="store_errors",
            route=Route.HUMAN_REVIEW,
            explanation=(
                "The EvidenceStore is incomplete or contains a rejected input: "
                + "; ".join(store.errors[:4])
                + ". No automatic payment decision is allowed."
            ),
            confidence=0.15,
            error_state=ErrorState.INVALID_INPUT,
            clause_ids=clause_ids,
            evidence_ids=_evidence_ids(store),
        )

    # Clear coverage refusal: the exclusion clause is decisive.
    if coverage.status == CoverageStatus.NOT_COVERED:
        clause_ids = list(coverage.clause_ids) or _clause_ids_for(store, "not_covered")
        evidence_ids = _evidence_ids(store, include_images=False)
        citations = _existing(store, evidence_ids + clause_ids)
        if inject_invalid_citation:
            citations.append("C-99")
        return DecisionOutput(
            claim_id=store.claim_id,
            decision=DecisionType.NOT_COVERED,
            route=Route.AUTOMATIC,
            fraud_score=store.fraud.score,
            fraud_signals=store.fraud.signals,
            eligible_amount_eur=0.0,
            citations=citations,
            evidence_citations=_existing(store, evidence_ids),
            clause_citations=_existing(store, clause_ids),
            confidence=round(coverage.confidence, 3),
            needs_human_review=False,
            explanation=(
                f"The claim is not covered. {coverage.rationale} "
                "No indemnity is payable under the supplied policy."
            ),
            coverage_rationale=coverage.rationale,
            error_state=None,
            errors=[],
        )

    if coverage.status == CoverageStatus.UNKNOWN:
        clause_ids = _clause_ids_for(store, "unknown")
        return _hold_decision(
            store,
            reason="coverage_unknown",
            route=Route.HUMAN_REVIEW,
            explanation=(
                "The incident cannot be mapped to a purchased coverage with sufficient confidence. "
                "A human reviewer must confirm the applicable guarantee."
            ),
            confidence=0.35,
            error_state=ErrorState.NEEDS_HUMAN_REVIEW,
            clause_ids=clause_ids,
            evidence_ids=_evidence_ids(store),
        )

    material_conflicts = store.consistency.status == ConsistencyStatus.INCONSISTENT
    missing_critical = any(
        issue.code in {"missing_repair_estimate", "missing_damage_image", "missing_declared_amount"}
        for issue in store.consistency.details
    )
    high_fraud = store.fraud.risk == FraudRisk.HIGH or store.fraud.score >= store.fraud.review_threshold
    medium_fraud = store.fraud.risk == FraudRisk.MEDIUM

    if material_conflicts or high_fraud:
        clause_ids = _clause_ids_for(store, "fraud_review")
        evidence_ids = _evidence_ids(store)
        issue_text = "; ".join(store.consistency.issues[:4]) or "multiple high-weight fraud signals"
        return _hold_decision(
            store,
            reason="fraud_review",
            route=Route.FRAUD_REVIEW,
            explanation=(
                "The file is routed to fraud review, not declined. "
                f"Fraud-risk score {store.fraud.score:.2f} (threshold {store.fraud.review_threshold:.2f}) "
                f"and material inconsistencies: {issue_text}. A fraud signal is not proof of fraud; "
                "no accusation or payment is made automatically."
            ),
            confidence=round(min(0.82, 0.5 + 0.3 * min(store.fraud.score, 1.0)), 3),
            error_state=ErrorState.NEEDS_HUMAN_REVIEW,
            clause_ids=clause_ids,
            evidence_ids=evidence_ids,
        )

    if missing_critical or store.consistency.status == ConsistencyStatus.AMBIGUOUS or medium_fraud:
        clause_ids = _clause_ids_for(store, "missing_evidence")
        evidence_ids = _evidence_ids(store)
        missing = [issue.code for issue in store.consistency.details if issue.code in {
            "missing_repair_estimate", "missing_damage_image", "missing_declared_amount",
            "image_extraction_failed", "document_extraction_failed", "damage_not_visible",
        }]
        reason = (
            "Missing or unusable critical evidence: " + ", ".join(missing)
            if missing
            else "The file is internally ambiguous and cannot be decided automatically."
        )
        return _hold_decision(
            store,
            reason="human_review",
            route=Route.HUMAN_REVIEW,
            explanation=(
                f"Human review required. {reason}. The system does not infer fraud from missing evidence; "
                "it requests the missing document or a reviewer confirmation."
            ),
            confidence=0.55,
            error_state=ErrorState.NEEDS_HUMAN_REVIEW,
            clause_ids=clause_ids,
            evidence_ids=evidence_ids,
        )

    # Covered, consistent, low fraud: automatic payment proposal.
    amount = _document_amount(store)
    if amount is None:
        amount = next(
            (
                float(evidence.attributes["amount_eur"])
                for evidence in store.evidences
                if evidence.source_type == "form" and "amount_eur" in evidence.attributes
            ),
            None,
        )
    deductible = float(store.policy.deductible_eur) if store.policy else 0.0
    eligible = round(max(0.0, (amount or 0.0) - deductible), 2)
    clause_ids = _clause_ids_for(store, "covered") or list(coverage.clause_ids)
    evidence_ids = _evidence_ids(store)
    citations = _existing(store, evidence_ids + clause_ids)
    if inject_invalid_citation:
        citations.append("C-99")
    confidence = round(min(0.98, 0.72 + 0.18 * coverage.confidence + 0.08 * (1 - store.fraud.score)), 3)
    explanation = (
        f"Collision damage is covered under the supplied policy. "
        f"The documented repair amount is {money(amount)}; the policy deductible is {money(deductible)}; "
        f"eligible indemnity is {money(amount)} - {money(deductible)} = {money(eligible)}. "
        "The EvidenceStore is consistent and no high-weight fraud signal was detected."
    )
    return DecisionOutput(
        claim_id=store.claim_id,
        decision=DecisionType.COVERED,
        route=Route.AUTOMATIC,
        fraud_score=store.fraud.score,
        fraud_signals=store.fraud.signals,
        eligible_amount_eur=eligible,
        citations=citations,
        evidence_citations=_existing(store, evidence_ids),
        clause_citations=_existing(store, clause_ids),
        confidence=confidence,
        needs_human_review=False,
        explanation=explanation,
        coverage_rationale=coverage.rationale,
        error_state=None,
        errors=[],
    )
