from __future__ import annotations

import re

from vericlaim.schema import validate_store_against_contract


def test_all_stores_validate_against_public_contract(bundles, sample_bundle):
    for bundle in list(bundles.values()) + [sample_bundle]:
        validate_store_against_contract(bundle.evidence_store)


def test_evidence_ids_are_unique_and_match_pattern(bundles):
    pattern = re.compile(r"^ev-[a-z0-9-]+$")
    for bundle in bundles.values():
        ids = [evidence.evidence_id for evidence in bundle.evidence_store.evidences]
        assert len(ids) == len(set(ids))
        assert all(pattern.match(evidence_id) for evidence_id in ids)


def test_store_contains_policy_contract_and_atomic_evidence(bundles):
    for bundle in bundles.values():
        store = bundle.evidence_store
        assert store.policy is not None
        assert store.contract is not None and store.contract.clauses
        assert store.evidences
        assert all(evidence.claim and evidence.source_ref for evidence in store.evidences)
        assert all(evidence.source_type in {"form", "image", "pdf", "audio", "contract"} for evidence in store.evidences)


def test_contract_clause_ids_are_unique(bundles):
    for bundle in bundles.values():
        ids = [clause.clause_id for clause in bundle.evidence_store.contract.clauses]
        assert len(ids) == len(set(ids))
        assert ids == sorted(ids, key=lambda value: int(re.search(r"(\d+)$", value).group(1)))


def test_sample_claim_has_four_modalities(sample_bundle):
    types = {evidence.source_type for evidence in sample_bundle.evidence_store.evidences}
    assert {"form", "image", "pdf", "contract"}.issubset(types)
    assert sample_bundle.decision.value == "covered"
    assert sample_bundle.eligible_amount_eur == 1550.0
