"""Measured evaluation, confusion matrices and per-100k operational projection."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np

from .data import Dataset, REPO_ROOT, load_history
from .models import CaseExpectation, CaseResult, DecisionType, EvaluationReport, FraudRisk, Route
from .orchestrator import Orchestrator


def _pct(value: float) -> float:
    return round(value * 100, 2)


def _decision_matrix(cases: list[CaseResult]) -> dict[str, dict[str, int]]:
    labels = [item.value for item in DecisionType]
    matrix = {expected: {predicted: 0 for predicted in labels} for expected in labels}
    for case in cases:
        matrix[case.expected.coverage_decision.value][case.predicted_decision.value] += 1
    return matrix


def _fraud_matrix(cases: list[CaseResult]) -> dict[str, dict[str, int]]:
    matrix = {"actual_high": {"predicted_high": 0, "predicted_not_high": 0}, "actual_not_high": {"predicted_high": 0, "predicted_not_high": 0}}
    for case in cases:
        actual = case.expected.fraud_risk == FraudRisk.HIGH
        predicted = case.predicted_fraud_risk == FraudRisk.HIGH
        row = "actual_high" if actual else "actual_not_high"
        col = "predicted_high" if predicted else "predicted_not_high"
        matrix[row][col] += 1
    return matrix


def _fraud_metrics(matrix: dict[str, dict[str, int]]) -> dict[str, float]:
    tp = matrix["actual_high"]["predicted_high"]
    fn = matrix["actual_high"]["predicted_not_high"]
    fp = matrix["actual_not_high"]["predicted_high"]
    tn = matrix["actual_not_high"]["predicted_not_high"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    accuracy = (tp + tn) / max(tp + tn + fp + fn, 1)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "accuracy": round(accuracy, 3),
    }


def _latency_stats(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    array = np.asarray(values, dtype=float)
    return {
        "mean_ms": round(float(array.mean()), 2),
        "p50_ms": round(float(np.percentile(array, 50)), 2),
        "p95_ms": round(float(np.percentile(array, 95)), 2),
        "min_ms": round(float(array.min()), 2),
        "max_ms": round(float(array.max()), 2),
    }


def evaluate_dataset(
    dataset_dir: str | Path,
    expected_path: str | Path | None = None,
    label: str | None = None,
    output_dir: str | Path | None = None,
    history_path: str | Path | None = None,
    write: bool = True,
) -> EvaluationReport:
    dataset_dir = Path(dataset_dir).resolve()
    expected_file = Path(expected_path) if expected_path else dataset_dir / "expected-results.json"
    label = label or dataset_dir.name
    expected_payload = json.loads(expected_file.read_text(encoding="utf-8"))
    expected_by_id = {item["claim_id"]: CaseExpectation.model_validate(item) for item in expected_payload}

    dataset = Dataset(dataset_dir, label=label)
    history = load_history(history_path)
    orchestrator = Orchestrator(history_path=history_path, output_dir=REPO_ROOT / "results" / "decisions")

    cases: list[CaseResult] = []
    bundles = []
    for claim in dataset.claims():
        expected = expected_by_id.get(claim.claim_id)
        if expected is None:
            continue
        bundle = orchestrator.run(claim, history=history, persist=False)
        bundles.append(bundle)
        checks_valid = all(check.exists and check.supports for check in bundle.citation_checks)
        if not bundle.citations:
            checks_valid = False
        required_found = all(cid in bundle.citations for cid in expected.required_citations)
        predicted_risk = bundle.evidence_store.fraud.risk
        cases.append(
            CaseResult(
                claim_id=claim.claim_id,
                expected=expected,
                predicted_decision=bundle.decision,
                predicted_route=bundle.route,
                fraud_score=bundle.fraud_score,
                predicted_fraud_risk=predicted_risk,
                correct_decision=bundle.decision == expected.coverage_decision,
                correct_route=bundle.route == expected.route,
                correct_fraud=predicted_risk == expected.fraud_risk if expected.fraud_risk else True,
                required_citations_found=required_found,
                citations_valid=checks_valid,
                needs_human_review=bundle.needs_human_review,
                latency_ms=bundle.metrics.total_latency_ms,
                error_state=bundle.error_state.value if bundle.error_state else None,
            )
        )

    if not cases:
        raise RuntimeError(f"No expected cases matched in {dataset_dir}")

    decision_accuracy = mean(1.0 if case.correct_decision else 0.0 for case in cases)
    route_accuracy = mean(1.0 if case.correct_route else 0.0 for case in cases)
    fraud_accuracy = mean(1.0 if case.correct_fraud else 0.0 for case in cases)
    citation_validity = mean(1.0 if case.citations_valid else 0.0 for case in cases)
    required_recall = mean(1.0 if case.required_citations_found else 0.0 for case in cases)
    automatic_rate = mean(1.0 if case.predicted_route == Route.AUTOMATIC else 0.0 for case in cases)
    human_rate = mean(1.0 if case.predicted_route == Route.HUMAN_REVIEW else 0.0 for case in cases)
    fraud_review_rate = mean(1.0 if case.predicted_route == Route.FRAUD_REVIEW else 0.0 for case in cases)
    abstention_rate = mean(1.0 if case.predicted_decision == DecisionType.UNDETERMINED else 0.0 for case in cases)
    covered_rate = mean(1.0 if case.predicted_decision == DecisionType.COVERED else 0.0 for case in cases)
    declined_rate = mean(1.0 if case.predicted_decision == DecisionType.NOT_COVERED else 0.0 for case in cases)
    fraud_alert_rate = mean(1.0 if case.predicted_fraud_risk == FraudRisk.HIGH else 0.0 for case in cases)

    expected_error_cases = [case for case in cases if case.expected.error_state]
    error_handling = (
        mean(
            1.0
            if case.predicted_route in {Route.HUMAN_REVIEW, Route.FRAUD_REVIEW} and case.error_state == case.expected.error_state
            else 0.0
            for case in expected_error_cases
        )
        if expected_error_cases
        else 1.0
    )

    # Extraction coverage: a readable estimate must yield an amount evidence.
    estimate_claims = 0
    estimate_with_amount = 0
    image_claims = 0
    image_analysed = 0
    for claim, bundle in zip([c for c in dataset.claims() if c.claim_id in expected_by_id], bundles):
        has_estimate = any(
            attachment.exists and "repair-estimate" in attachment.path and attachment.media_type in {"pdf", "text"}
            for attachment in claim.attachments
        )
        if has_estimate:
            estimate_claims += 1
            if any(
                evidence.source_type == "pdf" and "amount_eur" in evidence.attributes
                for evidence in bundle.evidence_store.evidences
            ):
                estimate_with_amount += 1
        has_images = any(attachment.media_type == "image" and attachment.exists for attachment in claim.attachments)
        if has_images:
            image_claims += 1
            if any(evidence.source_type == "image" for evidence in bundle.evidence_store.evidences):
                image_analysed += 1

    latency = _latency_stats([case.latency_ms for case in cases])
    fraud_matrix = _fraud_matrix(cases)
    fraud_metrics = _fraud_metrics(fraud_matrix)
    avg_latency_s = latency["mean_ms"] / 1000
    throughput_per_hour = round(3600 / avg_latency_s, 1) if avg_latency_s else 0.0
    n = 100_000
    manual_minutes_per_claim = 20.0
    hourly_cost_eur = 35.0
    compute_hours_per_100k = round(n * avg_latency_s / 3600, 2)
    manual_hours_per_100k = n * manual_minutes_per_claim / 60
    hours_saved_per_100k = round(max(0.0, manual_hours_per_100k - compute_hours_per_100k), 1)
    cost_saved_per_100k = round(hours_saved_per_100k * hourly_cost_eur, 2)

    per_100k = {
        "claims": n,
        "automatic": round(automatic_rate * n),
        "automatic_pct": _pct(automatic_rate),
        "human_review": round(human_rate * n),
        "human_review_pct": _pct(human_rate),
        "fraud_review": round(fraud_review_rate * n),
        "fraud_review_pct": _pct(fraud_review_rate),
        "covered": round(covered_rate * n),
        "covered_pct": _pct(covered_rate),
        "not_covered": round(declined_rate * n),
        "not_covered_pct": _pct(declined_rate),
        "undetermined": round(abstention_rate * n),
        "undetermined_pct": _pct(abstention_rate),
        "fraud_alerts": round(fraud_alert_rate * n),
        "fraud_alerts_pct": _pct(fraud_alert_rate),
        "estimated_compute_cost_eur": 0.0,
        "single_process_compute_hours": compute_hours_per_100k,
        "assumed_manual_minutes_per_claim": manual_minutes_per_claim,
        "assumed_hourly_cost_eur": hourly_cost_eur,
        "estimated_manual_hours_saved": hours_saved_per_100k,
        "estimated_manual_cost_saved_eur": cost_saved_per_100k,
    }

    metrics: dict[str, Any] = {
        "decision_accuracy": round(decision_accuracy, 3),
        "route_accuracy": round(route_accuracy, 3),
        "fraud_risk_accuracy": round(fraud_accuracy, 3),
        "citation_validity_rate": round(citation_validity, 3),
        "required_citation_recall": round(required_recall, 3),
        "automatic_rate": round(automatic_rate, 3),
        "human_review_rate": round(human_rate, 3),
        "fraud_review_rate": round(fraud_review_rate, 3),
        "abstention_rate": round(abstention_rate, 3),
        "covered_rate": round(covered_rate, 3),
        "not_covered_rate": round(declined_rate, 3),
        "error_handling_rate": round(error_handling, 3),
        "document_amount_extraction_recall": round(estimate_with_amount / estimate_claims, 3) if estimate_claims else 1.0,
        "image_analysis_coverage": round(image_analysed / image_claims, 3) if image_claims else 1.0,
        "fraud": fraud_metrics,
        "latency": latency,
        "throughput_claims_per_hour_single_process": throughput_per_hour,
        "estimated_cost_per_claim_eur": 0.0,
        "per_100k": per_100k,
        "case_count": len(cases),
        "evidence_count_avg": round(mean(len(bundle.evidence_store.evidences) for bundle in bundles), 2),
        "citation_count_avg": round(mean(len(bundle.citations) for bundle in bundles), 2),
    }

    notes = [
        "All claims, documents and images are synthetic; no real customer data is used.",
        "The four official cases are the acceptance set; this benchmark is a separate regression/holdout split.",
        "Cost is measured as 0 EUR because the default pipeline is local and deterministic (no paid API).",
        "The per-100k manual-time projection assumes 20 minutes of manual triage per claim and 35 EUR/hour; it is an explicit scenario, not a measured insurer baseline.",
        "The image baseline is a deterministic red-region segmentation with a paint guard; real photographs, repainted panels and low-contrast damage remain limitations.",
    ]

    report = EvaluationReport(
        generated_at=datetime.now().astimezone(),
        dataset=label,
        case_count=len(cases),
        metrics=metrics,
        confusion_matrix=_decision_matrix(cases),
        fraud_confusion_matrix=fraud_matrix,
        cases=cases,
        notes=notes,
    )

    if write:
        target = Path(output_dir) if output_dir else REPO_ROOT / "results"
        target.mkdir(parents=True, exist_ok=True)
        stem = "evaluation" if label in {"eval-benchmark", "benchmark"} else f"{label}-evaluation"
        (target / f"{stem}.json").write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (target / f"{stem}.md").write_text(render_markdown(report), encoding="utf-8")
        with (target / f"{stem}-cases.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    "claim_id",
                    "expected_decision",
                    "predicted_decision",
                    "expected_route",
                    "predicted_route",
                    "fraud_score",
                    "expected_fraud_risk",
                    "predicted_fraud_risk",
                    "decision_ok",
                    "route_ok",
                    "citations_valid",
                    "required_citations_found",
                    "latency_ms",
                    "error_state",
                ]
            )
            for case in cases:
                writer.writerow(
                    [
                        case.claim_id,
                        case.expected.coverage_decision.value,
                        case.predicted_decision.value,
                        case.expected.route.value,
                        case.predicted_route.value,
                        case.fraud_score,
                        case.expected.fraud_risk.value if case.expected.fraud_risk else "",
                        case.predicted_fraud_risk.value,
                        case.correct_decision,
                        case.correct_route,
                        case.citations_valid,
                        case.required_citations_found,
                        case.latency_ms,
                        case.error_state or "",
                    ]
                )
        make_charts(report, target / "figures", stem)

    return report


def render_markdown(report: EvaluationReport) -> str:
    metrics = report.metrics
    fraud = metrics["fraud"]
    latency = metrics["latency"]
    per_100k = metrics["per_100k"]
    lines = [
        f"# VeriClaim evaluation - {report.dataset}",
        "",
        f"Generated: {report.generated_at.isoformat(timespec='seconds')}  ",
        f"Cases: {report.case_count}",
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Decision accuracy | {metrics['decision_accuracy'] * 100:.1f}% |",
        f"| Routing accuracy | {metrics['route_accuracy'] * 100:.1f}% |",
        f"| Required-clause recall | {metrics['required_citation_recall'] * 100:.1f}% |",
        f"| Citation validity (exists + supported) | {metrics['citation_validity_rate'] * 100:.1f}% |",
        f"| Fraud-risk accuracy | {metrics['fraud_risk_accuracy'] * 100:.1f}% |",
        f"| Fraud precision / recall / F1 | {fraud['precision']:.2f} / {fraud['recall']:.2f} / {fraud['f1']:.2f} |",
        f"| Automatic rate | {metrics['automatic_rate'] * 100:.1f}% |",
        f"| Human review rate | {metrics['human_review_rate'] * 100:.1f}% |",
        f"| Fraud review rate | {metrics['fraud_review_rate'] * 100:.1f}% |",
        f"| Error-handling accuracy | {metrics['error_handling_rate'] * 100:.1f}% |",
        f"| Document amount extraction recall | {metrics['document_amount_extraction_recall'] * 100:.1f}% |",
        f"| Image analysis coverage | {metrics['image_analysis_coverage'] * 100:.1f}% |",
        f"| Mean / p95 latency | {latency['mean_ms']:.1f} ms / {latency['p95_ms']:.1f} ms |",
        f"| Throughput (single process) | {metrics['throughput_claims_per_hour_single_process']:.1f} claims/hour |",
        f"| Measured compute cost | {metrics['estimated_cost_per_claim_eur']:.2f} EUR/claim |",
        "",
        "## Per 100,000 claims (projected from measured mix)",
        "",
        "| Outcome | Count / 100k | Share |",
        "| --- | ---: | ---: |",
        f"| Automatic decisions | {per_100k['automatic']:,} | {per_100k['automatic_pct']:.1f}% |",
        f"| Human review | {per_100k['human_review']:,} | {per_100k['human_review_pct']:.1f}% |",
        f"| Fraud review | {per_100k['fraud_review']:,} | {per_100k['fraud_review_pct']:.1f}% |",
        f"| Covered | {per_100k['covered']:,} | {per_100k['covered_pct']:.1f}% |",
        f"| Not covered | {per_100k['not_covered']:,} | {per_100k['not_covered_pct']:.1f}% |",
        f"| Undetermined (abstention) | {per_100k['undetermined']:,} | {per_100k['undetermined_pct']:.1f}% |",
        f"| High fraud-risk alerts | {per_100k['fraud_alerts']:,} | {per_100k['fraud_alerts_pct']:.1f}% |",
        f"| Estimated compute cost | {per_100k['estimated_compute_cost_eur']:.2f} EUR | - |",
        f"| Single-process compute hours | {per_100k['single_process_compute_hours']:.1f} h | - |",
        f"| Manual hours saved (20 min/claim assumption) | {per_100k['estimated_manual_hours_saved']:.0f} h | - |",
        f"| Manual cost saved (35 EUR/h assumption) | {per_100k['estimated_manual_cost_saved_eur']:,.0f} EUR | - |",
        "",
        "## Confusion matrices",
        "",
        "Decision:",
        "",
        "| expected \\ predicted | covered | not_covered | undetermined |",
        "| --- | ---: | ---: | ---: |",
    ]
    for expected, row in report.confusion_matrix.items():
        lines.append(f"| {expected} | {row['covered']} | {row['not_covered']} | {row['undetermined']} |")
    lines += [
        "",
        "Fraud (positive = high risk):",
        "",
        "| | predicted high | predicted not high |",
        "| --- | ---: | ---: |",
        f"| actual high | {report.fraud_confusion_matrix['actual_high']['predicted_high']} | {report.fraud_confusion_matrix['actual_high']['predicted_not_high']} |",
        f"| actual not high | {report.fraud_confusion_matrix['actual_not_high']['predicted_high']} | {report.fraud_confusion_matrix['actual_not_high']['predicted_not_high']} |",
        "",
        "## Cases",
        "",
        "| Claim | Expected | Predicted | Route | Fraud | Citations | Latency |",
        "| --- | --- | --- | --- | ---: | --- | ---: |",
    ]
    for case in report.cases:
        marks = "OK" if case.correct_decision and case.correct_route else "DIFF"
        lines.append(
            f"| {case.claim_id} | {case.expected.coverage_decision.value} | {case.predicted_decision.value} | "
            f"{case.predicted_route.value} | {case.fraud_score:.2f} | "
            f"{'valid' if case.citations_valid else 'INVALID'} / req {'yes' if case.required_citations_found else 'no'} | "
            f"{case.latency_ms:.0f} ms {marks} |"
        )
    lines += ["", "## Notes", ""]
    lines += [f"- {note}" for note in report.notes]
    return "\n".join(lines) + "\n"


def make_charts(report: EvaluationReport, figure_dir: Path, stem: str) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:  # pragma: no cover - optional dev dependency
        return
    figure_dir.mkdir(parents=True, exist_ok=True)
    labels = [item.value for item in DecisionType]
    matrix = np.asarray([[report.confusion_matrix[e][p] for p in labels] for e in labels])

    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    image = ax.imshow(matrix, cmap="Blues")
    ax.set_xticks(range(len(labels)), labels, rotation=20)
    ax.set_yticks(range(len(labels)), labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Expected")
    ax.set_title("Decision confusion matrix")
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, str(matrix[i, j]), ha="center", va="center", color="black" if matrix[i, j] < matrix.max() * 0.7 else "white")
    fig.colorbar(image, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(figure_dir / f"{stem}-decision-matrix.png", dpi=180)
    plt.close(fig)

    fm = report.fraud_confusion_matrix
    fmatrix = np.asarray(
        [
            [fm["actual_high"]["predicted_high"], fm["actual_high"]["predicted_not_high"]],
            [fm["actual_not_high"]["predicted_high"], fm["actual_not_high"]["predicted_not_high"]],
        ]
    )
    fig, ax = plt.subplots(figsize=(4.8, 3.8))
    image = ax.imshow(fmatrix, cmap="Oranges")
    ax.set_xticks([0, 1], ["predicted high", "predicted not high"])
    ax.set_yticks([0, 1], ["actual high", "actual not high"])
    ax.set_title("Fraud-risk confusion matrix")
    for i in range(2):
        for j in range(2):
            ax.text(j, i, str(fmatrix[i, j]), ha="center", va="center", color="black")
    fig.colorbar(image, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(figure_dir / f"{stem}-fraud-matrix.png", dpi=180)
    plt.close(fig)

    route_counts = {
        "automatic": sum(1 for case in report.cases if case.predicted_route == Route.AUTOMATIC),
        "human_review": sum(1 for case in report.cases if case.predicted_route == Route.HUMAN_REVIEW),
        "fraud_review": sum(1 for case in report.cases if case.predicted_route == Route.FRAUD_REVIEW),
    }
    fig, ax = plt.subplots(figsize=(5.4, 3.4))
    ax.bar(route_counts.keys(), route_counts.values(), color=["#1f9d8b", "#d99a2b", "#c2453d"])
    ax.set_title("Routing distribution")
    ax.set_ylabel("Claims")
    for index, value in enumerate(route_counts.values()):
        ax.text(index, value + 0.05, str(value), ha="center")
    fig.tight_layout()
    fig.savefig(figure_dir / f"{stem}-routes.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.0, 3.4))
    ax.hist([case.latency_ms for case in report.cases], bins=min(8, max(3, len(report.cases) // 2)), color="#3e6fb0", edgecolor="white")
    ax.set_title("End-to-end latency per claim")
    ax.set_xlabel("Milliseconds")
    ax.set_ylabel("Claims")
    fig.tight_layout()
    fig.savefig(figure_dir / f"{stem}-latency.png", dpi=180)
    plt.close(fig)
