from __future__ import annotations

import pytest

from vericlaim.models import ConsistencyStatus, DecisionType, FraudRisk, Route


@pytest.mark.parametrize(
    "claim_id,expected_decision,expected_route,expected_fraud",
    [
        ("CLM-SYN-001", DecisionType.COVERED, Route.AUTOMATIC, FraudRisk.LOW),
        ("CLM-SYN-002", DecisionType.UNDETERMINED, Route.HUMAN_REVIEW, FraudRisk.UNKNOWN),
        ("CLM-SYN-003", DecisionType.UNDETERMINED, Route.FRAUD_REVIEW, FraudRisk.HIGH),
        ("CLM-SYN-004", DecisionType.NOT_COVERED, Route.AUTOMATIC, FraudRisk.LOW),
    ],
)
def test_official_cases_match_expected_labels(bundles, official_expected, claim_id, expected_decision, expected_route, expected_fraud):
    bundle = bundles[claim_id]
    expected = official_expected[claim_id]
    assert bundle.decision == expected_decision
    assert bundle.route == expected_route
    assert bundle.evidence_store.fraud.risk == expected_fraud
    assert bundle.decision.value == expected["coverage_decision"]
    assert bundle.route.value == expected["route"]
    assert all(citation in bundle.citations for citation in expected["required_citations"])
    assert bundle.needs_human_review == (expected_route != Route.AUTOMATIC)


def test_covered_case_applies_deductible(bundles):
    bundle = bundles["CLM-SYN-001"]
    assert bundle.eligible_amount_eur == 1550.0
    assert "C-01" in bundle.clause_citations
    assert "C-05" in bundle.clause_citations
    assert bundle.fraud_score < 0.35
    assert bundle.error_state is None


def test_missing_document_goes_to_human_review_without_fraud_accusation(bundles):
    bundle = bundles["CLM-SYN-002"]
    assert bundle.eligible_amount_eur is None
    assert "C-03" in bundle.citations
    assert bundle.error_state is not None
    assert bundle.error_state.value == "needs_human_review"
    assert "proof" not in bundle.explanation.lower() or "not proof" in bundle.explanation.lower()
    assert any(issue.code == "missing_repair_estimate" for issue in bundle.evidence_store.consistency.details)
    assert bundle.evidence_store.consistency.status == ConsistencyStatus.AMBIGUOUS


def test_contradictory_case_routes_to_fraud_review(bundles):
    bundle = bundles["CLM-SYN-003"]
    assert bundle.fraud_score >= 0.65
    assert "C-01" in bundle.clause_citations
    assert "C-04" in bundle.clause_citations
    assert any(issue.code == "estimate_before_incident" for issue in bundle.evidence_store.consistency.details)
    assert any(issue.code == "amount_mismatch" for issue in bundle.evidence_store.consistency.details)
    assert bundle.evidence_store.consistency.status == ConsistencyStatus.INCONSISTENT
    assert "not proof" in bundle.explanation.lower() or "not, by itself" in bundle.explanation.lower()


def test_exclusion_case_is_decided_automatically(bundles):
    bundle = bundles["CLM-SYN-004"]
    assert bundle.decision == DecisionType.NOT_COVERED
    assert bundle.eligible_amount_eur == 0.0
    assert bundle.clause_citations == ["C-02"]
    assert bundle.fraud_score < 0.35
    assert bundle.error_state is None
