"""Three-level citation validation: identity, type and evidential support."""

from __future__ import annotations

from .errors import CitationValidationError
from .models import CitationCheck, DecisionOutput, EvidenceStore


def classify_citation(citation: str, store: EvidenceStore) -> str:
    if citation in store.evidence_map():
        return "evidence"
    if citation in store.clause_map():
        return "clause"
    if citation.startswith("ev-"):
        return "evidence"
    return "clause"


def build_checks(decision: DecisionOutput, store: EvidenceStore) -> list[CitationCheck]:
    evidence_map = store.evidence_map()
    clause_map = store.clause_map()
    checks: list[CitationCheck] = []
    for citation in decision.citations:
        kind = classify_citation(citation, store)
        if kind == "evidence":
            evidence = evidence_map.get(citation)
            exists = evidence is not None
            supports = bool(
                exists
                and evidence
                and len(evidence.claim.strip()) >= 8
                and evidence.confidence > 0
            )
            detail = (
                "Atomic evidence exists in the EvidenceStore and its claim is non-empty."
                if exists
                else "Evidence id is absent from the EvidenceStore."
            )
        else:
            clause = clause_map.get(citation)
            exists = clause is not None
            supports = bool(exists and clause and len(clause.text.strip()) >= 20)
            detail = (
                "Clause id exists in the supplied contract and has substantive text."
                if exists
                else "Clause id is absent from the supplied contract."
            )
        checks.append(
            CitationCheck(
                citation=citation,
                kind=kind,
                exists=exists,
                supports=supports,
                detail=detail,
            )
        )
    return checks


def validate_decision(decision: DecisionOutput, store: EvidenceStore) -> list[CitationCheck]:
    """Reject a decision if any citation is invented or unsupported.

    This is the hard gate that prevents an arbitrator from writing a plausible
    explanation with a non-existent evidence or clause id.
    """

    if not decision.citations:
        raise CitationValidationError("Decision contains no citations", missing=[])

    declared = list(decision.citations)
    declared += list(decision.evidence_citations)
    declared += list(decision.clause_citations)
    declared = list(dict.fromkeys(declared))
    missing = [cid for cid in declared if cid not in store.citation_ids()]
    if missing:
        raise CitationValidationError(
            f"Decision cites ids that do not exist in the EvidenceStore/contract: {', '.join(missing)}",
            missing=missing,
        )

    for cid in decision.evidence_citations:
        if cid not in store.evidence_map():
            raise CitationValidationError(f"Evidence citation does not exist: {cid}", missing=[cid])
    for cid in decision.clause_citations:
        if cid not in store.clause_map():
            raise CitationValidationError(f"Clause citation does not exist: {cid}", missing=[cid])

    checks = build_checks(decision, store)
    unsupported = [check.citation for check in checks if not (check.exists and check.supports)]
    if unsupported:
        raise CitationValidationError(
            f"Citations exist but are unsupported: {', '.join(unsupported)}", missing=unsupported
        )
    return checks


def required_citations_found(decision: DecisionOutput, required: list[str]) -> bool:
    return all(item in decision.citations for item in required)


def safe_evidence_ids(store: EvidenceStore, limit: int = 5) -> list[str]:
    preferred = [
        "ev-form-incident-date",
        "ev-form-incident-type",
        "ev-form-amount",
        "ev-contract-coverage-assessment",
    ]
    ids = [cid for cid in preferred if cid in store.evidence_map()]
    if not ids:
        ids = [evidence.evidence_id for evidence in store.evidences[:limit]]
    return ids[:limit]


def safe_clause_ids(store: EvidenceStore, limit: int = 2) -> list[str]:
    if not store.contract:
        return []
    ids = list(store.contract.relevant_clause_ids)
    if not ids:
        ids = [clause.clause_id for clause in store.contract.clauses[:limit]]
    return ids[:limit]
