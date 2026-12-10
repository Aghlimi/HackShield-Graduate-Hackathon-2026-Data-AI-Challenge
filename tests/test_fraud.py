from __future__ import annotations

from vericlaim.models import FraudRisk


def test_fraud_scores_stay_in_bounds(bundles):
    for bundle in bundles.values():
        assert 0.0 <= bundle.fraud_score <= 1.0
        assert bundle.evidence_store.fraud.score == bundle.fraud_score
        assert all(0.0 <= detail.weight <= 1.0 for detail in bundle.evidence_store.fraud.details)


def test_contradictory_case_has_multiple_explainable_signals(bundles):
    bundle = bundles["CLM-SYN-003"]
    codes = {detail.code for detail in bundle.evidence_store.fraud.details}
    assert bundle.fraud_score >= 0.65
    assert bundle.evidence_store.fraud.risk == FraudRisk.HIGH
    assert {"estimate_before_incident", "amount_mismatch"}.issubset(codes)
    assert all(detail.explanation for detail in bundle.evidence_store.fraud.details)
    assert all(detail.evidence_ids for detail in bundle.evidence_store.fraud.details)


def test_missing_evidence_is_unknown_not_accused(bundles):
    bundle = bundles["CLM-SYN-002"]
    assert bundle.evidence_store.fraud.risk == FraudRisk.UNKNOWN
    assert bundle.fraud_score < 0.35
    assert any(issue.code == "missing_repair_estimate" for issue in bundle.evidence_store.consistency.details)


def test_excluded_claim_has_no_indemnity_exposure(bundles):
    bundle = bundles["CLM-SYN-004"]
    assert bundle.evidence_store.fraud.risk == FraudRisk.LOW
    assert any(detail.code == "no_payout_exposure" for detail in bundle.evidence_store.fraud.details)


def test_clean_claim_has_no_material_signal(bundles):
    bundle = bundles["CLM-SYN-001"]
    assert bundle.fraud_score < 0.35
    assert bundle.evidence_store.fraud.details == []
