from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from vericlaim import api
from vericlaim.orchestrator import Orchestrator


def test_api_workspace_and_review_flow(monkeypatch, tmp_path):
    monkeypatch.setattr(Orchestrator, "persist", lambda self, bundle: Path("/tmp/vericlaim-test-noop.json"))
    monkeypatch.setattr(api, "REVIEWS_FILE", tmp_path / "reviews.json")
    api.STATE["bundles"].clear()
    api.STATE["datasets"].clear()
    with TestClient(api.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["mode"] == "local-deterministic"

        index = client.get("/")
        assert index.status_code == 200
        assert "VeriClaim" in index.text

        claims = client.get("/api/claims").json()["claims"]
        assert {item["claim_id"] for item in claims} >= {"CLM-SYN-001", "CLM-SYN-004", "CLM-DEMO-001"}

        bundle = client.get("/api/claims/CLM-SYN-001").json()
        assert bundle["decision"] == "covered"
        assert bundle["eligible_amount_eur"] == 1550.0

        processed = client.post("/api/claims/CLM-SYN-003/process", json={}).json()
        assert processed["route"] == "fraud_review"
        assert processed["fraud_score"] >= 0.65

        queue = client.get("/api/review-queue").json()
        queue_ids = {item["claim_id"] for item in queue["queue"]}
        assert "CLM-SYN-002" in queue_ids

        review = client.post(
            "/api/reviews/CLM-SYN-002",
            json={"reviewer": "qa@vericlaim.local", "decision": "undetermined", "notes": "Requested estimate."},
        )
        assert review.status_code == 200
        assert review.json()["bundle"]["review"]["reviewer"] == "qa@vericlaim.local"
        assert "CLM-SYN-002" not in {
            item["claim_id"] for item in client.get("/api/review-queue").json()["queue"]
        }

        download = client.get("/api/claims/CLM-SYN-001/download")
        assert download.status_code == 200
        assert "CLM-SYN-001-decision.json" in download.headers["content-disposition"]

        assert client.get("/api/claims/UNKNOWN").status_code == 404
