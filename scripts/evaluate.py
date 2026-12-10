#!/usr/bin/env python3
"""Run the official cases, regression benchmark and holdout; write all artefacts."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vericlaim.data import Dataset, REPO_ROOT
from vericlaim.evaluation import evaluate_dataset
from vericlaim.orchestrator import Orchestrator

RESULTS = REPO_ROOT / "results"
DECISIONS = RESULTS / "decisions"


def run_demo() -> dict:
    DECISIONS.mkdir(parents=True, exist_ok=True)
    orchestrator = Orchestrator(output_dir=DECISIONS)
    rows = []
    for root, label in ((REPO_ROOT / "data" / "synthetic-dataset", "synthetic"), (REPO_ROOT / "data" / "sample-claim", "sample")):
        dataset = Dataset(root, label=label)
        for claim in dataset.claims():
            bundle = orchestrator.run(claim, persist=True)
            rows.append(
                {
                    "claim_id": bundle.claim_id,
                    "dataset": label,
                    "decision": bundle.decision.value,
                    "route": bundle.route.value,
                    "fraud_score": bundle.fraud_score,
                    "eligible_amount_eur": bundle.eligible_amount_eur,
                    "confidence": bundle.confidence,
                    "needs_human_review": bundle.needs_human_review,
                    "clauses": bundle.clause_citations,
                    "evidence": len(bundle.evidence_store.evidences),
                    "citations": len(bundle.citations),
                    "latency_ms": bundle.metrics.total_latency_ms,
                    "error_state": bundle.error_state.value if bundle.error_state else None,
                }
            )
    shutil.copy2(DECISIONS / "CLM-SYN-001.json", RESULTS / "example-decision.json")
    (RESULTS / "demo-summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    lines = [
        "# VeriClaim demo summary",
        "",
        "| Claim | Decision | Route | Fraud | Eligible EUR | Clauses | Evidence | Citations | Latency |",
        "| --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| {row['claim_id']} | {row['decision']} | {row['route']} | {row['fraud_score']:.2f} | "
            f"{row['eligible_amount_eur'] if row['eligible_amount_eur'] is not None else '-'} | "
            f"{', '.join(row['clauses']) or '-'} | {row['evidence']} | {row['citations']} | {row['latency_ms']:.0f} ms |"
        )
    (RESULTS / "demo-summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"rows": rows}


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    official = evaluate_dataset(
        REPO_ROOT / "data" / "synthetic-dataset",
        label="official-cases",
        write=True,
    )
    regression = evaluate_dataset(
        REPO_ROOT / "data" / "eval-benchmark",
        label="eval-benchmark",
        write=True,
    )
    holdout = evaluate_dataset(
        REPO_ROOT / "data" / "holdout-benchmark",
        label="holdout-benchmark",
        write=True,
    )
    demo = run_demo()

    summary = {
        "official_acceptance": {
            "cases": official.case_count,
            "decision_accuracy": official.metrics["decision_accuracy"],
            "route_accuracy": official.metrics["route_accuracy"],
            "citation_validity_rate": official.metrics["citation_validity_rate"],
            "required_citation_recall": official.metrics["required_citation_recall"],
            "all_cases_match": all(case.correct_decision and case.correct_route for case in official.cases),
        },
        "regression_benchmark": {
            "cases": regression.case_count,
            **{key: regression.metrics[key] for key in (
                "decision_accuracy", "route_accuracy", "fraud_risk_accuracy",
                "citation_validity_rate", "required_citation_recall", "automatic_rate",
                "human_review_rate", "fraud_review_rate", "error_handling_rate",
                "latency", "throughput_claims_per_hour_single_process",
            )},
        },
        "holdout_benchmark": {
            "cases": holdout.case_count,
            **{key: holdout.metrics[key] for key in (
                "decision_accuracy", "route_accuracy", "fraud_risk_accuracy",
                "citation_validity_rate", "required_citation_recall", "automatic_rate",
                "human_review_rate", "fraud_review_rate", "error_handling_rate",
                "latency", "throughput_claims_per_hour_single_process",
            )},
            "per_100k": holdout.metrics["per_100k"],
            "fraud": holdout.metrics["fraud"],
        },
        "demo": demo,
    }
    vision_stress_path = RESULTS / "vision-stress.json"
    if vision_stress_path.exists():
        summary["vision_stress"] = json.loads(vision_stress_path.read_text(encoding="utf-8"))
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("VeriClaim evaluation")
    print("=" * 78)
    for label, report in (("Official 4 cases", official), ("Regression (20)", regression), ("Holdout (12)", holdout)):
        metrics = report.metrics
        print(
            f"{label:18} decision={metrics['decision_accuracy'] * 100:5.1f}%  "
            f"route={metrics['route_accuracy'] * 100:5.1f}%  "
            f"citations={metrics['citation_validity_rate'] * 100:5.1f}%  "
            f"fraud-F1={metrics['fraud']['f1']:.2f}  "
            f"p95={metrics['latency']['p95_ms']:.0f} ms"
        )
    per_100k = holdout.metrics["per_100k"]
    print("-" * 78)
    print(
        "Per 100,000 claims (holdout mix): "
        f"automatic {per_100k['automatic']:,} ({per_100k['automatic_pct']:.1f}%), "
        f"human review {per_100k['human_review']:,} ({per_100k['human_review_pct']:.1f}%), "
        f"fraud review {per_100k['fraud_review']:,} ({per_100k['fraud_review_pct']:.1f}%), "
        f"fraud alerts {per_100k['fraud_alerts']:,} ({per_100k['fraud_alerts_pct']:.1f}%)"
    )
    print(f"Artefacts: {RESULTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
