from __future__ import annotations

import pytest

from vericlaim.citations import build_checks, validate_decision
from vericlaim.errors import CitationValidationError
from vericlaim.models import DecisionOutput


def _decision(bundle, citations):
    return DecisionOutput(
        claim_id=bundle.claim_id,
        decision=bundle.decision,
        route=bundle.route,
        fraud_score=bundle.fraud_score,
        citations=citations,
        confidence=bundle.confidence,
        needs_human_review=bundle.needs_human_review,
        explanation=bundle.explanation,
    )


def test_invented_clause_is_rejected(bundles):
    store = bundles["CLM-SYN-001"].evidence_store
    decision = _decision(bundles["CLM-SYN-001"], ["C-99"])
    with pytest.raises(CitationValidationError) as exc:
        validate_decision(decision, store)
    assert "C-99" in exc.value.missing


def test_invented_evidence_is_rejected(bundles):
    store = bundles["CLM-SYN-001"].evidence_store
    decision = _decision(bundles["CLM-SYN-001"], ["ev-invented-damage"])
    with pytest.raises(CitationValidationError):
        validate_decision(decision, store)


def test_empty_citations_are_rejected(bundles):
    store = bundles["CLM-SYN-001"].evidence_store
    with pytest.raises(CitationValidationError):
        validate_decision(_decision(bundles["CLM-SYN-001"], []), store)


def test_real_citations_exist_and_are_supported(bundles):
    bundle = bundles["CLM-SYN-001"]
    checks = build_checks(bundle, bundle.evidence_store)
    assert checks
    assert all(check.exists and check.supports for check in checks)


def test_fault_injection_is_rejected_then_regenerated(orchestrator, synthetic_dataset):
    claim = synthetic_dataset.get_claim("CLM-SYN-001")
    bundle = orchestrator.run(claim, persist=False, fault_injection="invalid_citation")
    steps = {event.step: event for event in bundle.trace}
    assert steps["citation_validation"].status == "rejected"
    assert steps["citation_validation.retry"].status == "ok"
    assert "C-99" not in bundle.citations
    assert bundle.decision.value == "covered"
    assert all(check.exists and check.supports for check in bundle.citation_checks)


def test_all_required_official_citations_are_present(bundles, official_expected):
    for claim_id, expected in official_expected.items():
        assert all(citation in bundles[claim_id].citations for citation in expected["required_citations"])
