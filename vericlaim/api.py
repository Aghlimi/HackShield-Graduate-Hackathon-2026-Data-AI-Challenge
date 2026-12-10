"""FastAPI review workspace and evaluation dashboard."""

from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .data import REPO_ROOT, default_datasets
from .models import DecisionBundle, DecisionType, ReviewRecord, TraceEvent
from .orchestrator import Orchestrator

DASHBOARD = Path(__file__).resolve().parent / "dashboard" / "index.html"
RESULTS = REPO_ROOT / "results"
REVIEWS_FILE = RESULTS / "reviews.json"

STATE: dict[str, Any] = {
    "datasets": {},
    "bundles": {},
    "lock": threading.RLock(),
    "orchestrator": None,
}


class ReviewRequest(BaseModel):
    reviewer: str = Field(default="reviewer@vericlaim.local", min_length=2)
    decision: DecisionType
    notes: str = ""
    final_amount_eur: float | None = Field(default=None, ge=0)


class ProcessRequest(BaseModel):
    fault_injection: str | None = None


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _bootstrap() -> None:
    datasets = default_datasets()
    demo_datasets = {
        name: dataset
        for name, dataset in datasets.items()
        if name in {"synthetic", "sample"}
    }
    orchestrator = Orchestrator(output_dir=RESULTS / "decisions")
    bundles: dict[str, DecisionBundle] = {}
    for dataset in demo_datasets.values():
        for claim in dataset.claims():
            try:
                bundles[claim.claim_id] = orchestrator.run(claim, persist=True)
            except Exception as exc:  # pragma: no cover - keeps the dashboard up
                print(f"bootstrap failed for {claim.claim_id}: {exc}")
    reviews = _load_reviews()
    for claim_id, payload in reviews.items():
        bundle = bundles.get(claim_id)
        if bundle is None or not isinstance(payload, dict):
            continue
        review_payload = payload.get("review")
        if isinstance(review_payload, dict):
            try:
                bundle.review = ReviewRecord.model_validate(review_payload)
            except Exception:
                continue
    STATE["datasets"] = demo_datasets
    STATE["bundles"] = bundles
    STATE["orchestrator"] = orchestrator


def _find_claim(claim_id: str):
    for dataset in STATE["datasets"].values():
        for claim in dataset.claims():
            if claim.claim_id == claim_id:
                return claim
    raise HTTPException(status_code=404, detail=f"Unknown claim_id: {claim_id}")


def _bundle(claim_id: str) -> DecisionBundle:
    with STATE["lock"]:
        bundle = STATE["bundles"].get(claim_id)
        if bundle is not None:
            return bundle
    claim = _find_claim(claim_id)
    bundle = STATE["orchestrator"].run(claim, persist=True)
    with STATE["lock"]:
        STATE["bundles"][claim_id] = bundle
    return bundle


def _summary(bundle: DecisionBundle) -> dict[str, Any]:
    return {
        "claim_id": bundle.claim_id,
        "dataset": bundle.dataset,
        "decision": bundle.decision.value,
        "route": bundle.route.value,
        "fraud_score": bundle.fraud_score,
        "fraud_risk": bundle.evidence_store.fraud.risk.value,
        "confidence": bundle.confidence,
        "eligible_amount_eur": bundle.eligible_amount_eur,
        "needs_human_review": bundle.needs_human_review,
        "error_state": bundle.error_state.value if bundle.error_state else None,
        "clause_citations": bundle.clause_citations,
        "citation_count": len(bundle.citations),
        "evidence_count": len(bundle.evidence_store.evidences),
        "latency_ms": bundle.metrics.total_latency_ms,
        "review": bundle.review.model_dump(mode="json") if bundle.review else None,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    _bootstrap()
    yield


app = FastAPI(
    title="VeriClaim",
    version="1.0.0",
    description="Explainable, traceable multimodal automobile claim adjudication prototype.",
    lifespan=lifespan,
)


@app.get("/")
def index():
    if not DASHBOARD.exists():
        raise HTTPException(status_code=500, detail="Dashboard asset missing")
    return FileResponse(DASHBOARD, media_type="text/html")


@app.get("/api/health")
def health():
    bundles = STATE["bundles"]
    return {
        "status": "ok",
        "version": "1.0.0",
        "mode": "local-deterministic",
        "paid_api_calls": 0,
        "claim_count": len(bundles),
        "review_queue": sum(1 for bundle in bundles.values() if bundle.needs_human_review),
        "human_reviews_recorded": sum(1 for bundle in bundles.values() if bundle.review),
        "server_time": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


@app.get("/api/claims")
def list_claims():
    rows = []
    for claim_id, bundle in STATE["bundles"].items():
        claim = _find_claim(claim_id)
        payload = _summary(bundle)
        payload.update(
            {
                "incident_date": claim.incident_date.isoformat() if claim.incident_date else None,
                "incident_type": claim.incident_type,
                "estimated_amount_eur": claim.estimated_amount_eur,
                "description": claim.description,
                "policy_id": claim.policy_id,
            }
        )
        rows.append(payload)
    rows.sort(key=lambda item: item["claim_id"])
    return {"claims": rows}


@app.get("/api/claims/{claim_id}")
def get_claim(claim_id: str):
    return _bundle(claim_id).model_dump(mode="json")


@app.post("/api/claims/{claim_id}/process")
def process_claim(claim_id: str, request: ProcessRequest | None = Body(default=None)):
    claim = _find_claim(claim_id)
    fault = request.fault_injection if request else None
    bundle = STATE["orchestrator"].run(claim, persist=True, fault_injection=fault)
    with STATE["lock"]:
        STATE["bundles"][claim_id] = bundle
    return bundle.model_dump(mode="json")


@app.get("/api/claims/{claim_id}/letter", response_class=PlainTextResponse)
def get_letter(claim_id: str):
    return _bundle(claim_id).letter


@app.get("/api/claims/{claim_id}/download")
def download_claim(claim_id: str):
    bundle = _bundle(claim_id)
    return JSONResponse(
        bundle.model_dump(mode="json"),
        headers={"Content-Disposition": f'attachment; filename="{claim_id}-decision.json"'},
    )


@app.get("/api/evaluation")
def evaluation():
    summary = _load_json(RESULTS / "summary.json")
    regression = _load_json(RESULTS / "evaluation.json")
    holdout = _load_json(RESULTS / "holdout-benchmark-evaluation.json")
    official = _load_json(RESULTS / "official-cases-evaluation.json")
    return {
        "summary": summary,
        "official": official,
        "regression": regression,
        "holdout": holdout,
        "vision_stress": _load_json(RESULTS / "vision-stress.json"),
        "artefacts": {
            "report_pdf": str((REPO_ROOT / "docs" / "VeriClaim_Report.pdf").relative_to(REPO_ROOT)),
            "readme": str((REPO_ROOT / "README.md").relative_to(REPO_ROOT)),
            "example_decision": str((RESULTS / "example-decision.json").relative_to(REPO_ROOT)),
        },
    }


def _load_reviews() -> dict[str, Any]:
    payload = _load_json(REVIEWS_FILE)
    return payload if isinstance(payload, dict) else {}


@app.get("/api/review-queue")
def review_queue(include_reviewed: bool = False):
    rows = []
    for bundle in STATE["bundles"].values():
        if not bundle.needs_human_review:
            continue
        if bundle.review and not include_reviewed:
            continue
        rows.append(_summary(bundle))
    rows.sort(key=lambda item: (-item["fraud_score"], item["claim_id"]))
    return {"queue": rows, "count": len(rows)}


@app.post("/api/reviews/{claim_id}")
def submit_review(claim_id: str, request: ReviewRequest):
    bundle = _bundle(claim_id)
    record = ReviewRecord(
        reviewer=request.reviewer,
        decision=request.decision,
        notes=request.notes,
        reviewed_at=datetime.now().astimezone(),
        previous_route=bundle.route,
        final_amount_eur=request.final_amount_eur,
    )
    bundle.review = record
    bundle.trace.append(
        TraceEvent(
            step="human_review",
            agent="reviewer",
            status="recorded",
            duration_ms=0.0,
            detail=f"Reviewer decision: {request.decision.value}; notes: {request.notes[:160]}",
            error_state=None,
        )
    )
    STATE["orchestrator"].persist(bundle)
    with STATE["lock"]:
        reviews = _load_reviews()
        reviews[claim_id] = {
            "claim_id": claim_id,
            "review": record.model_dump(mode="json"),
            "system_decision": bundle.decision.value,
            "system_route": bundle.route.value,
            "fraud_score": bundle.fraud_score,
            "clauses": bundle.clause_citations,
        }
        REVIEWS_FILE.parent.mkdir(parents=True, exist_ok=True)
        REVIEWS_FILE.write_text(json.dumps(reviews, indent=2, ensure_ascii=False), encoding="utf-8")
        STATE["bundles"][claim_id] = bundle
    return {"status": "recorded", "bundle": bundle.model_dump(mode="json")}


@app.get("/api/reviews")
def list_reviews():
    return {"reviews": _load_reviews()}


@app.get("/api/status", response_class=PlainTextResponse)
def status_text():
    lines = ["VeriClaim status", f"claims={len(STATE['bundles'])}"]
    for bundle in sorted(STATE["bundles"].values(), key=lambda item: item.claim_id):
        lines.append(
            f"{bundle.claim_id}: {bundle.decision.value} / {bundle.route.value} / "
            f"fraud={bundle.fraud_score:.2f} / citations={len(bundle.citations)} / "
            f"latency={bundle.metrics.total_latency_ms:.0f}ms"
        )
    return "\n".join(lines)


def run(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    import uvicorn

    uvicorn.run("vericlaim.api:app", host=host, port=port, reload=reload)
