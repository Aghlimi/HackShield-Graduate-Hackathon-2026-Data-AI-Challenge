from __future__ import annotations

import json

import pytest

from vericlaim.data import REPO_ROOT


def _expected(dataset_path):
    payload = json.loads((dataset_path / "expected-results.json").read_text(encoding="utf-8"))
    return payload


@pytest.mark.parametrize("dataset_name", ["eval-benchmark", "holdout-benchmark"])
def test_all_benchmark_cases_match_labels(orchestrator, dataset_name):
    root = REPO_ROOT / "data" / dataset_name
    from vericlaim.data import Dataset

    dataset = Dataset(root, label=dataset_name)
    expected = {item["claim_id"]: item for item in _expected(root)}
    for claim in dataset.claims():
        label = expected[claim.claim_id]
        bundle = orchestrator.run(claim, persist=False)
        assert bundle.decision.value == label["coverage_decision"], claim.claim_id
        assert bundle.route.value == label["route"], claim.claim_id
        assert bundle.evidence_store.fraud.risk.value == label["fraud_risk"], claim.claim_id
        assert all(citation in bundle.citations for citation in label["required_citations"]), claim.claim_id
        assert all(check.exists and check.supports for check in bundle.citation_checks), claim.claim_id
        if label.get("error_state"):
            assert bundle.error_state is not None
            assert bundle.error_state.value == label["error_state"], claim.claim_id
        elif bundle.route.value == "automatic":
            assert bundle.error_state is None, claim.claim_id
        else:
            # Human/fraud review is itself an explicit abstention state.
            assert bundle.error_state is not None, claim.claim_id
            assert bundle.error_state.value == "needs_human_review", claim.claim_id
