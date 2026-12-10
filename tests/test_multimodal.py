from __future__ import annotations

from vericlaim.agents.documents import run_document_agent
from vericlaim.agents.vision import run_vision_agent


def test_repair_estimate_extraction(sample_dataset):
    claim = sample_dataset.claims()[0]
    outcome = run_document_agent(claim)
    attributes = {evidence.evidence_id: evidence.attributes for evidence in outcome.evidences}
    assert outcome.status.value == "ok"
    assert attributes["ev-pdf-repair-estimate-amount"]["amount_eur"] == 1850.0
    assert attributes["ev-pdf-repair-estimate-date"]["document_date"] == "2026-11-18"
    assert attributes["ev-pdf-repair-estimate-reference"]["reference"] == "DEV-DEMO-001"
    assert "aile avant gauche" in attributes["ev-pdf-repair-estimate-zone"]["zone"]


def test_vision_distinguishes_damaged_and_clear_views(sample_dataset):
    claim = sample_dataset.claims()[0]
    outcome = run_vision_agent(claim)
    by_id = {evidence.evidence_id: evidence for evidence in outcome.evidences}
    assert outcome.status.value == "ok"
    assert by_id["ev-image-left-side-damage"].attributes["damage_detected"] is True
    assert by_id["ev-image-left-side-damage"].attributes["severity"] == "moderate"
    assert by_id["ev-image-front-bumper-clear"].attributes["damage_detected"] is False
    assert by_id["ev-image-rear-view-clear"].attributes["damage_detected"] is False
    assert by_id["ev-image-left-side-damage"].confidence >= 0.8


def test_form_agent_emits_auditable_fields(sample_dataset):
    from vericlaim.agents.form import run_form_agent

    claim = sample_dataset.claims()[0]
    outcome = run_form_agent(claim)
    ids = {evidence.evidence_id for evidence in outcome.evidences}
    assert {
        "ev-form-incident-date",
        "ev-form-incident-type",
        "ev-form-amount",
        "ev-form-policy-reference",
        "ev-form-description",
    }.issubset(ids)
    assert all(evidence.source_type == "form" for evidence in outcome.evidences)
    assert all(evidence.source_ref.startswith("claim.json") for evidence in outcome.evidences)
