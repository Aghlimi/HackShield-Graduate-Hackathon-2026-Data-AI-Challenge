from __future__ import annotations

import json


def test_same_claim_produces_same_semantic_decision(orchestrator, synthetic_dataset):
    claim = synthetic_dataset.get_claim("CLM-SYN-003")
    first = orchestrator.run(claim, persist=False)
    second = orchestrator.run(claim, persist=False)
    ignored = {"generated_at", "decision_id", "trace", "metrics"}
    first_payload = first.model_dump(mode="json", exclude=ignored)
    second_payload = second.model_dump(mode="json", exclude=ignored)
    first_payload["evidence_store"].pop("agent_runs", None)
    second_payload["evidence_store"].pop("agent_runs", None)
    assert first_payload == second_payload
    assert json.dumps(
        first.evidence_store.model_dump(mode="json", exclude={"agent_runs"}), sort_keys=True
    ) == json.dumps(
        second.evidence_store.model_dump(mode="json", exclude={"agent_runs"}), sort_keys=True
    )


def test_claim_order_does_not_change_decisions(synthetic_dataset):
    from vericlaim.orchestrator import Orchestrator

    claims = synthetic_dataset.claims()
    forward_orchestrator = Orchestrator()
    reverse_orchestrator = Orchestrator()
    forward = {claim.claim_id: forward_orchestrator.run(claim, persist=False) for claim in claims}
    reverse = {claim.claim_id: reverse_orchestrator.run(claim, persist=False) for claim in reversed(claims)}
    for claim_id in forward:
        assert forward[claim_id].decision == reverse[claim_id].decision
        assert forward[claim_id].route == reverse[claim_id].route
        assert forward[claim_id].fraud_score == reverse[claim_id].fraud_score
        assert forward[claim_id].citations == reverse[claim_id].citations
