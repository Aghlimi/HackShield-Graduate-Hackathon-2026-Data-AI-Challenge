"""Command-line interface: demo, process, explain, evaluate, validate, serve."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .data import Dataset, default_datasets, find_claim
from .evaluation import evaluate_dataset
from .orchestrator import Orchestrator
from .schema import validate_store_against_contract


def _print_bundle(bundle, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(bundle.model_dump(mode="json"), indent=2, ensure_ascii=False))
        return
    print(f"\n{'=' * 78}")
    print(f"{bundle.claim_id} | {bundle.decision.value.upper()} | route={bundle.route.value}")
    print(f"fraud={bundle.fraud_score:.3f}  confidence={bundle.confidence:.3f}  eligible={bundle.eligible_amount_eur}")
    print(f"citations ({len(bundle.citations)}): {', '.join(bundle.citations)}")
    print(f"error_state: {bundle.error_state.value if bundle.error_state else '-'}")
    print(f"latency: {bundle.metrics.total_latency_ms:.1f} ms")
    print(f"\nExplanation:\n{bundle.explanation}")
    if bundle.evidence_store.fraud.details:
        print("\nFraud signals:")
        for signal in bundle.evidence_store.fraud.details:
            print(f"  [{signal.weight:.2f}] {signal.code}: {signal.explanation}")
    if bundle.evidence_store.consistency.issues:
        print("\nConsistency issues:")
        for issue in bundle.evidence_store.consistency.issues:
            print(f"  - {issue}")
    print(f"\nLetter:\n{bundle.letter[:1200]}")


def cmd_demo(args) -> int:
    datasets = default_datasets()
    orchestrator = Orchestrator(
        output_dir=Path(args.output) if args.output else None,
    )
    selected = [datasets[key] for key in ("synthetic", "sample") if key in datasets]
    rows = []
    for dataset in selected:
        for claim in dataset.claims():
            bundle = orchestrator.run(claim, persist=True)
            rows.append(bundle)
            _print_bundle(bundle)
    print(f"\n{'-' * 78}\nDemo decisions written to {orchestrator.output_dir}")
    print(f"Processed {len(rows)} claims; automatic={sum(1 for b in rows if b.route.value == 'automatic')}, "
          f"human={sum(1 for b in rows if b.route.value == 'human_review')}, "
          f"fraud={sum(1 for b in rows if b.route.value == 'fraud_review')}")
    return 0


def cmd_process(args) -> int:
    datasets = default_datasets()
    dataset, claim = find_claim(datasets, args.claim_id)
    orchestrator = Orchestrator(output_dir=Path(args.output) if args.output else None)
    bundle = orchestrator.run(claim, persist=True, fault_injection=args.fault)
    _print_bundle(bundle, as_json=args.json)
    return 0


def cmd_evaluate(args) -> int:
    from .data import REPO_ROOT

    targets = [
        (REPO_ROOT / "data" / "synthetic-dataset", "official-cases"),
        (REPO_ROOT / "data" / "eval-benchmark", "eval-benchmark"),
        (REPO_ROOT / "data" / "holdout-benchmark", "holdout-benchmark"),
    ]
    if args.only:
        targets = [item for item in targets if args.only in item[1]]
    for path, label in targets:
        report = evaluate_dataset(path, label=label, write=True)
        metrics = report.metrics
        print(
            f"{label:20} cases={report.case_count:2d} "
            f"decision={metrics['decision_accuracy'] * 100:5.1f}% "
            f"route={metrics['route_accuracy'] * 100:5.1f}% "
            f"citations={metrics['citation_validity_rate'] * 100:5.1f}% "
            f"fraud-F1={metrics['fraud']['f1']:.2f} "
            f"p95={metrics['latency']['p95_ms']:.0f}ms"
        )
    return 0


def cmd_validate(args) -> int:
    datasets = default_datasets()
    orchestrator = Orchestrator()
    count = 0
    for key in ("synthetic", "sample"):
        for claim in datasets[key].claims():
            bundle = orchestrator.run(claim, persist=False)
            validate_store_against_contract(bundle.evidence_store)
            count += 1
            print(f"schema OK  {bundle.claim_id:16} evidences={len(bundle.evidence_store.evidences):2d} citations={len(bundle.citations):2d}")
    print(f"\n{count} EvidenceStores validate against contracts/evidence-store.schema.json")
    return 0


def cmd_serve(args) -> int:
    from .api import run

    run(host=args.host, port=args.port, reload=args.reload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vericlaim", description="Explainable automobile claim adjudication prototype")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="Run the sample + four official synthetic claims and persist decisions")
    demo.add_argument("--output", default=None, help="Decision output directory")
    demo.set_defaults(func=cmd_demo)

    process = sub.add_parser("process", help="Process one claim")
    process.add_argument("claim_id")
    process.add_argument("--json", action="store_true", help="Print the full JSON bundle")
    process.add_argument("--fault", default=None, choices=[None, "invalid_citation"], help="Fault injection for the citation gate")
    process.add_argument("--output", default=None, help="Decision output directory")
    process.set_defaults(func=cmd_process)

    evaluate = sub.add_parser("evaluate", help="Run official, regression and holdout benchmarks")
    evaluate.add_argument("--only", default=None, help="Filter by label substring")
    evaluate.set_defaults(func=cmd_evaluate)

    validate = sub.add_parser("validate", help="Validate EvidenceStores against the public JSON schema")
    validate.set_defaults(func=cmd_validate)

    serve = sub.add_parser("serve", help="Start the FastAPI dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"vericlaim: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
