from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from vericlaim.data import REPO_ROOT, Dataset
from vericlaim.orchestrator import Orchestrator


def _dataset(tmp_path: Path) -> Dataset:
    root = tmp_path / "perturbed-dataset"
    (root / "contracts").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "data" / "synthetic-dataset" / "policies.json", root / "policies.json")
    shutil.copy2(
        REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md",
        root / "contracts" / "auto-policy-synthetic.md",
    )
    estimate = str(REPO_ROOT / "data" / "sample-claim" / "repair-estimate.txt")
    left = str(REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg")
    corrupt = root / "corrupt.svg"
    corrupt.write_text("<svg><unclosed>", encoding="utf-8")
    unsupported = root / "scan.xyz"
    unsupported.write_text("not a supported attachment", encoding="utf-8")
    claims = [
        {
            "claim_id": "CLM-TEST-MISSING",
            "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-10-10", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [estimate, str(root / "does-not-exist.svg")],
        },
        {
            "claim_id": "CLM-TEST-CORRUPT",
            "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-10-11", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [str(corrupt), estimate],
        },
        {
            "claim_id": "CLM-TEST-UNSUPPORTED",
            "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-10-12", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [str(unsupported)],
        },
        {
            "claim_id": "CLM-TEST-DATE",
            "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "not-a-date", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [left, estimate],
        },
        {
            "claim_id": "CLM-TEST-POLICY",
            "policy_id": "POL-DOES-NOT-EXIST",
            "incident": {"date": "2026-10-13", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [left, estimate],
        },
        {
            "claim_id": "CLM-TEST-BEFORE",
            "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-12-01", "type": "collision", "description": "Side impact while parking."},
            "estimated_amount_eur": 1850,
            "attachments": [left, estimate],
        },
    ]
    (root / "claims.json").write_text(json.dumps(claims), encoding="utf-8")
    return Dataset(root, label="perturbed")


def test_perturbations_are_handled_safely(tmp_path):
    dataset = _dataset(tmp_path)
    orchestrator = Orchestrator(output_dir=tmp_path / "decisions")
    bundles = {claim.claim_id: orchestrator.run(claim, persist=False) for claim in dataset.claims()}

    for claim_id in ("CLM-TEST-MISSING", "CLM-TEST-UNSUPPORTED", "CLM-TEST-DATE", "CLM-TEST-POLICY"):
        bundle = bundles[claim_id]
        assert bundle.decision.value == "undetermined", claim_id
        assert bundle.route.value == "human_review", claim_id
        assert bundle.error_state is not None and bundle.error_state.value == "invalid_input", claim_id
        assert all(check.exists and check.supports for check in bundle.citation_checks), claim_id

    corrupt = bundles["CLM-TEST-CORRUPT"]
    assert corrupt.route.value == "human_review"
    assert corrupt.error_state is not None and corrupt.error_state.value == "needs_human_review"
    assert any(issue.code in {"image_extraction_failed", "missing_damage_image"} for issue in corrupt.evidence_store.consistency.details)

    contradictory = bundles["CLM-TEST-BEFORE"]
    assert contradictory.route.value == "fraud_review"
    assert contradictory.fraud_score >= 0.65
    assert any(issue.code == "estimate_before_incident" for issue in contradictory.evidence_store.consistency.details)
