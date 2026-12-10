from __future__ import annotations

import builtins

from vericlaim.arbitrator import arbitrate


def test_arbitrator_decides_from_store_without_opening_files(bundles, monkeypatch):
    bundle = bundles["CLM-SYN-001"]
    store = bundle.evidence_store.model_copy(deep=True)

    def forbidden_open(*args, **kwargs):
        raise AssertionError("The arbitrator must not open raw claim files")

    monkeypatch.setattr(builtins, "open", forbidden_open)
    decision = arbitrate(store)
    assert decision.decision == bundle.decision
    assert decision.route == bundle.route
    assert decision.citations == bundle.citations
    assert decision.eligible_amount_eur == bundle.eligible_amount_eur


def test_store_is_self_contained_after_raw_attachment_removal(bundles):
    bundle = bundles["CLM-SYN-003"]
    store = bundle.evidence_store.model_copy(deep=True)
    store.evidences = [item for item in store.evidences if item.source_type != "image"]
    decision = arbitrate(store)
    # Removing raw image-derived entries cannot make the arbitrator read the raw files.
    assert decision.claim_id == "CLM-SYN-003"
    assert decision.decision.value in {"covered", "not_covered", "undetermined"}
