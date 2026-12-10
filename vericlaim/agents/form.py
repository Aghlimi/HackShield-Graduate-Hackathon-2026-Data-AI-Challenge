"""Form specialist: turns the structured FNOL into atomic evidence."""

from __future__ import annotations

from pathlib import Path

from ..models import AgentStatus, Evidence, ExtractionField, NormalizedClaim
from ..utils import money
from .base import AgentOutcome, timed


def _field(name: str, value: str, evidence_id: str, source_ref: str, normalized: str | float | None = None) -> ExtractionField:
    return ExtractionField(
        field=name,
        value=value,
        confidence=1.0,
        source_ref=source_ref,
        evidence_id=evidence_id,
        normalized=normalized,
    )


def run_form_agent(claim: NormalizedClaim) -> AgentOutcome:
    outcome = AgentOutcome(agent="form")
    source = f"{Path(claim.source_file).name}#/{'incident' if claim.raw.get('incident') else ''}"
    with timed(outcome):
        evidences: list[Evidence] = []
        fields: list[ExtractionField] = []

        if claim.incident_date:
            evidence_id = "ev-form-incident-date"
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/date",
                    claim=f"The claim form declares the incident date as {claim.incident_date.isoformat()}.",
                    confidence=1.0,
                    attributes={"incident_date": claim.incident_date.isoformat()},
                    agent="form",
                )
            )
            fields.append(_field("incident_date", claim.incident_date.isoformat(), evidence_id, f"{source}/date", claim.incident_date.isoformat()))

        evidence_id = "ev-form-incident-type"
        evidences.append(
            Evidence(
                evidence_id=evidence_id,
                source_type="form",
                source_ref=f"{source}/type",
                claim=f"The claim form classifies the incident as '{claim.incident_type}'.",
                confidence=1.0,
                attributes={"incident_type": claim.incident_type},
                agent="form",
            )
        )
        fields.append(_field("incident_type", claim.incident_type, evidence_id, f"{source}/type", claim.incident_type))

        if claim.description:
            evidence_id = "ev-form-description"
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/description",
                    claim=f"The declared incident description is: {claim.description}",
                    confidence=0.97,
                    attributes={"description": claim.description, "length": len(claim.description)},
                    agent="form",
                )
            )
            fields.append(_field("description", claim.description, evidence_id, f"{source}/description", claim.description))

        if claim.estimated_amount_eur is not None:
            evidence_id = "ev-form-amount"
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/estimated_amount_eur",
                    claim=f"The claim form declares an estimated repair amount of {money(claim.estimated_amount_eur)}.",
                    confidence=1.0,
                    attributes={"amount_eur": claim.estimated_amount_eur, "currency": "EUR"},
                    agent="form",
                )
            )
            fields.append(_field("estimated_amount_eur", str(claim.estimated_amount_eur), evidence_id, f"{source}/estimated_amount_eur", claim.estimated_amount_eur))

        if claim.policy:
            evidence_id = "ev-form-policy-reference"
            policy = claim.policy
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/policy",
                    claim=(
                        f"The claim references policy {policy.policy_id} "
                        f"({policy.product}), with coverages: {', '.join(policy.coverage) or 'not listed'} "
                        f"and a deductible of {money(policy.deductible_eur)}."
                    ),
                    confidence=1.0,
                    attributes={
                        "policy_id": policy.policy_id,
                        "product": policy.product,
                        "coverage": policy.coverage,
                        "deductible_eur": policy.deductible_eur,
                        "effective_from": policy.effective_from.isoformat() if policy.effective_from else None,
                        "effective_to": policy.effective_to.isoformat() if policy.effective_to else None,
                    },
                    agent="form",
                )
            )
            fields.append(_field("policy_id", policy.policy_id, evidence_id, f"{source}/policy", policy.policy_id))

        if claim.declared_at:
            evidence_id = "ev-form-declared-at"
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/declared_at",
                    claim=f"The claim was declared on {claim.declared_at.isoformat()}.",
                    confidence=1.0,
                    attributes={"declared_at": claim.declared_at.isoformat()},
                    agent="form",
                )
            )
            fields.append(_field("declared_at", claim.declared_at.isoformat(), evidence_id, f"{source}/declared_at", claim.declared_at.isoformat()))

        if claim.reported_by:
            evidence_id = "ev-form-reported-by"
            evidences.append(
                Evidence(
                    evidence_id=evidence_id,
                    source_type="form",
                    source_ref=f"{source}/reported_by",
                    claim=f"The claim was reported by: {claim.reported_by}.",
                    confidence=0.95,
                    attributes={"reported_by": claim.reported_by},
                    agent="form",
                )
            )
            fields.append(_field("reported_by", str(claim.reported_by), evidence_id, f"{source}/reported_by", claim.reported_by))

        outcome.evidences = evidences
        outcome.fields = fields
        outcome.status = AgentStatus.OK if evidences else AgentStatus.FAILED
        outcome.detail = f"Extracted {len(evidences)} atomic form facts."
        if not evidences:
            outcome.errors.append("form_extraction_empty")
            outcome.error_state = "extraction_failed"
    return outcome
