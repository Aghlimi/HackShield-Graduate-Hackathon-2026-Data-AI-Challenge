#!/usr/bin/env python3
"""Build the reproducible synthetic regression/holdout benchmarks.

All source files are synthetic and already present in the repository. The
script only writes claim metadata and two deliberately degraded attachments;
it copies the synthetic contract and policy register so each benchmark folder
is self-contained.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYNTHETIC = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"


def attachment(name: str) -> str:
    return f"../sample-claim/{name}"


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    (path / "contracts").mkdir(parents=True)
    (path / "files").mkdir(parents=True)
    shutil.copy2(SYNTHETIC / "contracts" / "auto-policy-synthetic.md", path / "contracts" / "auto-policy-synthetic.md")
    shutil.copy2(SYNTHETIC / "policies.json", path / "policies.json")
    (path / "files" / "scan.xyz").write_text("unsupported placeholder file", encoding="utf-8")
    (path / "files" / "corrupt-image.svg").write_text("<svg><unclosed>", encoding="utf-8")


def claim(
    claim_id: str,
    policy_id: str,
    incident_date: str,
    incident_type: str,
    description: str,
    amount: float,
    attachments: list[str],
    *,
    declared_at: str | None = None,
) -> dict:
    payload = {
        "claim_id": claim_id,
        "policy_id": policy_id,
        "incident": {
            "date": incident_date,
            "type": incident_type,
            "description": description,
        },
        "estimated_amount_eur": amount,
        "attachments": attachments,
        "reported_by": "policyholder",
    }
    if declared_at:
        payload["declared_at"] = declared_at
    return payload


def expected(
    claim_id: str,
    decision: str,
    route: str,
    fraud_risk: str,
    required: list[str],
    error_state: str | None = None,
    notes: str = "",
) -> dict:
    return {
        "claim_id": claim_id,
        "coverage_decision": decision,
        "route": route,
        "fraud_risk": fraud_risk,
        "required_citations": required,
        "error_state": error_state,
        "notes": notes,
    }


def build_regression() -> None:
    path = ROOT / "data" / "eval-benchmark"
    prepare_dir(path)
    left = attachment("damage-left-side.svg")
    front = attachment("damage-front-bumper.svg")
    rear = attachment("damage-rear-view.svg")
    estimate = attachment("repair-estimate.txt")

    claims = [
        claim("CLM-EVAL-001", "POL-SYN-AUTO-001", "2026-10-05", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-002", "POL-SYN-AUTO-002", "2026-10-12", "collision", "Lateral impact at low speed.", 1850, [left, estimate]),
        claim("CLM-EVAL-003", "POL-SYN-AUTO-001", "2026-10-20", "collision", "Side impact while parking.", 1850, [left]),
        claim("CLM-EVAL-004", "POL-SYN-AUTO-001", "2026-10-22", "collision", "Side impact while parking.", 1850, [estimate]),
        claim("CLM-EVAL-005", "POL-SYN-AUTO-001", "2026-11-20", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-006", "POL-SYN-AUTO-001", "2026-10-01", "collision", "Side impact while parking.", 6000, [left, estimate]),
        claim("CLM-EVAL-007", "POL-SYN-AUTO-002", "2027-01-15", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-008", "POL-SYN-AUTO-004", "2026-10-10", "mechanical_failure", "Engine failure without a collision.", 3100, [estimate]),
        claim("CLM-EVAL-009", "POL-SYN-AUTO-001", "2026-10-15", "collision", "Front impact at low speed.", 1850, [front, estimate]),
        claim("CLM-EVAL-010", "POL-SYN-AUTO-001", "2026-10-20", "collision", "Side impact while parking.", 1850, [left, estimate], declared_at="2026-09-15T09:00:00Z"),
        claim("CLM-EVAL-011", "POL-SYN-AUTO-001", "2026-10-18", "collision", "Side impact while parking.", 1850, ["files/scan.xyz"]),
        claim("CLM-EVAL-012", "POL-SYN-AUTO-001", "2026-10-19", "collision", "Side impact while parking.", 1850, ["files/corrupt-image.svg", estimate]),
        claim("CLM-EVAL-013", "POL-SYN-AUTO-001", "2026-11-17", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-014", "POL-SYN-AUTO-003", "2026-10-25", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-015", "POL-SYN-AUTO-001", "2026-08-01", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-016", "POL-SYN-AUTO-001", "2026-10-05", "collision", "Lateral impact while parking.", 1850, [left, front, rear, estimate]),
        claim("CLM-EVAL-017", "POL-SYN-AUTO-001", "2026-10-06", "collision", "Side impact while parking.", 2000, [left, estimate]),
        claim("CLM-EVAL-018", "POL-SYN-AUTO-001", "2026-10-07", "collision", "Side impact while parking.", 1850, []),
        claim("CLM-EVAL-019", "POL-SYN-AUTO-001", "not-a-date", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-EVAL-020", "POL-UNKNOWN", "2026-10-09", "collision", "Side impact while parking.", 1850, [left, estimate]),
    ]

    expected_results = [
        expected("CLM-EVAL-001", "covered", "automatic", "low", ["C-01", "C-05"], notes="Clean collision, deductible applied."),
        expected("CLM-EVAL-002", "covered", "automatic", "low", ["C-01", "C-05"], notes="Different policy/deductible, same evidence."),
        expected("CLM-EVAL-003", "undetermined", "human_review", "unknown", ["C-03"], notes="Repair estimate missing; fraud risk is unknown, not low."),
        expected("CLM-EVAL-004", "undetermined", "human_review", "unknown", ["C-03"], notes="Damage image missing; fraud risk is unknown, not low."),
        expected("CLM-EVAL-005", "undetermined", "fraud_review", "high", ["C-01", "C-04"], notes="Estimate predates incident."),
        expected("CLM-EVAL-006", "undetermined", "fraud_review", "high", ["C-01", "C-04"], notes="Declared amount 3.2x estimate."),
        expected("CLM-EVAL-007", "not_covered", "automatic", "low", ["C-01"], notes="Incident outside policy period."),
        expected("CLM-EVAL-008", "not_covered", "automatic", "low", ["C-02"], notes="Mechanical failure excluded."),
        expected("CLM-EVAL-009", "undetermined", "human_review", "low", ["C-03", "C-01"], notes="Declared damage not visible; evidence gap, not fraud."),
        expected("CLM-EVAL-010", "undetermined", "fraud_review", "high", ["C-01", "C-04"], notes="Declaration date precedes incident."),
        expected("CLM-EVAL-011", "undetermined", "human_review", "unknown", [], "invalid_input", "Unsupported attachment type; no usable evidence."),
        expected("CLM-EVAL-012", "undetermined", "human_review", "unknown", ["C-03"], "needs_human_review", "Corrupt image; low-quality state surfaced."),
        expected("CLM-EVAL-013", "undetermined", "fraud_review", "high", ["C-01", "C-04"], notes="Duplicate of a warehouse claim."),
        expected("CLM-EVAL-014", "covered", "automatic", "low", ["C-01", "C-05"], notes="Policy with 750 EUR deductible."),
        expected("CLM-EVAL-015", "undetermined", "human_review", "low", ["C-03"], notes="Estimate dated 109 days after incident."),
        expected("CLM-EVAL-016", "covered", "automatic", "low", ["C-01", "C-05"], notes="Multi-image evidence, one damaged and two clear views."),
        expected("CLM-EVAL-017", "covered", "automatic", "low", ["C-01", "C-05"], notes="8% amount tolerance, still covered."),
        expected("CLM-EVAL-018", "undetermined", "human_review", "unknown", ["C-03"], notes="No attachments at all; fraud risk is unknown."),
        expected("CLM-EVAL-019", "undetermined", "human_review", "low", [], "invalid_input", "Invalid incident date."),
        expected("CLM-EVAL-020", "undetermined", "human_review", "low", [], "invalid_input", "Unknown policy."),
    ]

    write_json(path / "claims.json", claims)
    write_json(path / "expected-results.json", expected_results)
    write_json(
        path / "metadata.json",
        {
            "name": "VeriClaim synthetic regression benchmark",
            "version": "1.0",
            "cases": len(claims),
            "source": "Generated from data/synthetic-dataset and data/sample-claim attachments; all data fictional.",
            "purpose": "Regression and error-handling coverage. The four official cases remain the acceptance set.",
        },
    )
    (path / "README.md").write_text(
        "# Synthetic regression benchmark\n\n"
        "20 labelled cases derived from the repository's synthetic claim pack. They cover clean coverage, "
        "missing evidence, temporal contradictions, amount inflation, policy expiry, exclusions, duplicate "
        "claims, invalid types, corrupt images and unsupported policies.\n\n"
        "Every claim, amount, date and identifier is fictional. The benchmark is reproducible with "
        "`python scripts/build_benchmark.py`; it is a regression set, not a claim of real-world accuracy.\n",
        encoding="utf-8",
    )


def build_holdout() -> None:
    """A second, differently-parameterised split kept for the final evaluation."""
    path = ROOT / "data" / "holdout-benchmark"
    prepare_dir(path)
    left = attachment("damage-left-side.svg")
    front = attachment("damage-front-bumper.svg")
    estimate = attachment("repair-estimate.txt")

    claims = [
        claim("CLM-HOLD-001", "POL-SYN-AUTO-001", "2026-09-12", "collision", "Left side scraped in a car park.", 1850, [left, estimate]),
        claim("CLM-HOLD-002", "POL-SYN-AUTO-002", "2026-09-20", "collision", "Low-speed lateral impact.", 1850, [left, estimate]),
        claim("CLM-HOLD-003", "POL-SYN-AUTO-003", "2026-09-28", "collision", "Side impact while manoeuvring.", 1850, [left, estimate]),
        claim("CLM-HOLD-004", "POL-SYN-AUTO-001", "2026-09-30", "collision", "Side impact while parking.", 1850, [estimate]),
        claim("CLM-HOLD-005", "POL-SYN-AUTO-001", "2026-10-02", "collision", "Side impact while parking.", 1850, [left]),
        claim("CLM-HOLD-006", "POL-SYN-AUTO-001", "2026-11-19", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-HOLD-007", "POL-SYN-AUTO-001", "2026-09-05", "collision", "Side impact while parking.", 7400, [left, estimate]),
        claim("CLM-HOLD-008", "POL-SYN-AUTO-002", "2027-01-03", "collision", "Side impact while parking.", 1850, [left, estimate]),
        claim("CLM-HOLD-009", "POL-SYN-AUTO-004", "2026-09-15", "mechanical_failure", "Gearbox failure, no collision.", 2900, [estimate]),
        claim("CLM-HOLD-010", "POL-SYN-AUTO-001", "2026-09-17", "collision", "Front impact.", 1850, [front, estimate]),
        claim("CLM-HOLD-011", "POL-SYN-AUTO-001", "2026-09-18", "collision", "Side impact while parking.", 1850, [left, estimate], declared_at="2026-08-30T10:00:00Z"),
        claim("CLM-HOLD-012", "POL-SYN-AUTO-001", "2026-09-19", "collision", "Side impact while parking.", 1850, ["files/scan.xyz"]),
    ]
    expected_results = [
        expected("CLM-HOLD-001", "covered", "automatic", "low", ["C-01", "C-05"]),
        expected("CLM-HOLD-002", "covered", "automatic", "low", ["C-01", "C-05"]),
        expected("CLM-HOLD-003", "covered", "automatic", "low", ["C-01", "C-05"]),
        expected("CLM-HOLD-004", "undetermined", "human_review", "unknown", ["C-03"]),
        expected("CLM-HOLD-005", "undetermined", "human_review", "unknown", ["C-03"]),
        expected("CLM-HOLD-006", "undetermined", "fraud_review", "high", ["C-01", "C-04"]),
        expected("CLM-HOLD-007", "undetermined", "fraud_review", "high", ["C-01", "C-04"]),
        expected("CLM-HOLD-008", "not_covered", "automatic", "low", ["C-01"]),
        expected("CLM-HOLD-009", "not_covered", "automatic", "low", ["C-02"]),
        expected("CLM-HOLD-010", "undetermined", "human_review", "low", ["C-03", "C-01"]),
        expected("CLM-HOLD-011", "undetermined", "fraud_review", "high", ["C-01", "C-04"]),
        expected("CLM-HOLD-012", "undetermined", "human_review", "unknown", [], "invalid_input"),
    ]
    write_json(path / "claims.json", claims)
    write_json(path / "expected-results.json", expected_results)
    write_json(
        path / "metadata.json",
        {
            "name": "VeriClaim synthetic holdout benchmark",
            "version": "1.0",
            "cases": len(claims),
            "source": "Generated from synthetic attachments with different dates/amounts from the regression set.",
            "purpose": "Final evaluation split, executed once after the rules were frozen.",
        },
    )
    (path / "README.md").write_text(
        "# Synthetic holdout benchmark\n\n"
        "12 labelled cases with dates and amounts not used while developing the decision rules. "
        "The split is executed once for the final report. All identifiers and events are fictional.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    build_regression()
    build_holdout()
    print("Built data/eval-benchmark (20 cases) and data/holdout-benchmark (12 cases)")
