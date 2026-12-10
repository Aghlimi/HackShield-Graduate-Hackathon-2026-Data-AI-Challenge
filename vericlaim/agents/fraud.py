"""Explainable fraud-risk aggregation using a calibrated weighted noisy-OR."""

from __future__ import annotations

from typing import Any

from ..models import (
    Consistency,
    CoverageAssessment,
    CoverageStatus,
    Evidence,
    FraudAssessment,
    FraudRisk,
    FraudSignalDetail,
    NormalizedClaim,
)
from ..utils import parse_iso_date, relative_difference

HIGH_THRESHOLD = 0.65
MEDIUM_THRESHOLD = 0.35

NARRATIVE_FLAGS = (
    "alleged",
    "overnight",
    "no witness",
    "no witnesses",
    "cash",
    "urgent",
    "total loss",
    "major damage",
    "suspicious",
    "unknown driver",
    "staged",
    "incoh",
)


def _first(evidences: list[Evidence], source_type: str, key: str):
    for evidence in evidences:
        if evidence.source_type == source_type:
            value = evidence.attributes.get(key)
            if value is not None:
                return evidence, value
    return None, None


def _all(evidences: list[Evidence], source_type: str, key: str) -> list[tuple[Evidence, Any]]:
    found: list[tuple[Evidence, Any]] = []
    for evidence in evidences:
        if evidence.source_type == source_type:
            value = evidence.attributes.get(key)
            if value is not None:
                found.append((evidence, value))
    return found


def _risk(score: float) -> FraudRisk:
    if score >= HIGH_THRESHOLD:
        return FraudRisk.HIGH
    if score >= MEDIUM_THRESHOLD:
        return FraudRisk.MEDIUM
    return FraudRisk.LOW


def _reference_of(entry: dict[str, Any], estimate_reference: str | None) -> str | None:
    return str(entry.get("estimate_reference") or entry.get("reference") or estimate_reference or "") or None


def run_fraud_agent(
    claim: NormalizedClaim,
    evidences: list[Evidence],
    coverage: CoverageAssessment,
    consistency: Consistency,
    history: list[dict[str, Any]] | None = None,
) -> FraudAssessment:
    history = history or []

    if coverage.status == CoverageStatus.NOT_COVERED:
        detail = FraudSignalDetail(
            code="no_payout_exposure",
            label="No indemnity exposure",
            weight=0.0,
            severity="low",
            evidence_ids=[],
            explanation=(
                "The claim is excluded from coverage, so there is no payout exposure to score. "
                "Any documentation inconsistency is retained in the audit trail for sampling."
            ),
        )
        return FraudAssessment(
            score=0.12,
            signals=["no_payout_exposure: excluded claim has no indemnity exposure; not scored as fraud"],
            details=[detail],
            risk=FraudRisk.LOW,
            review_threshold=HIGH_THRESHOLD,
        )

    details: list[FraudSignalDetail] = []

    def add(code: str, label: str, weight: float, severity: str, evidence_ids: list[str], explanation: str) -> None:
        details.append(
            FraudSignalDetail(
                code=code,
                label=label,
                weight=weight,
                severity=severity,  # type: ignore[arg-type]
                evidence_ids=[item for item in evidence_ids if item],
                explanation=explanation,
            )
        )

    incident_date = claim.incident_date
    incident_date_evidence, incident_date_value = _first(evidences, "form", "incident_date")
    if incident_date is None and incident_date_value:
        incident_date = parse_iso_date(incident_date_value)
    declared_at_evidence, declared_at_value = _first(evidences, "form", "declared_at")
    declared_at = parse_iso_date(declared_at_value) if declared_at_value else claim.declared_at
    amount_evidence, amount_value = _first(evidences, "form", "amount_eur")
    declared_amount = float(amount_value) if amount_value is not None else claim.estimated_amount_eur
    estimate_amount_evidence = _all(evidences, "pdf", "amount_eur")
    estimate_date_evidence = _all(evidences, "pdf", "document_date")
    reference_evidence = _all(evidences, "pdf", "reference")
    image_evidence = _all(evidences, "image", "severity")

    estimate_reference = str(reference_evidence[0][1]) if reference_evidence else None

    if incident_date and estimate_date_evidence:
        for evidence, value in estimate_date_evidence:
            estimate_date = parse_iso_date(value)
            if estimate_date and estimate_date < incident_date:
                add(
                    "estimate_before_incident",
                    "Repair estimate predates the incident",
                    weight=0.65,
                    severity="high",
                    evidence_ids=[evidence.evidence_id, incident_date_evidence.evidence_id if incident_date_evidence else ""],
                    explanation=(
                        f"Estimate dated {estimate_date.isoformat()} precedes declared incident "
                        f"{incident_date.isoformat()} by {(incident_date - estimate_date).days} days."
                    ),
                )
                break

    if incident_date and declared_at and declared_at < incident_date:
        add(
            "declaration_before_incident",
            "Claim declared before the incident",
            weight=0.65,
            severity="high",
            evidence_ids=[declared_at_evidence.evidence_id if declared_at_evidence else "", incident_date_evidence.evidence_id if incident_date_evidence else ""],
            explanation=(
                f"Declaration date {declared_at.isoformat()} precedes the incident date "
                f"{incident_date.isoformat()}."
            ),
        )

    if declared_amount is not None:
        for evidence, value in estimate_amount_evidence:
            estimate_amount = float(value)
            difference = relative_difference(declared_amount, estimate_amount)
            if difference is not None and difference > 0.50:
                add(
                    "amount_mismatch",
                    "Declared amount conflicts with the repair estimate",
                    weight=0.50,
                    severity="high",
                    evidence_ids=[amount_evidence.evidence_id if amount_evidence else "", evidence.evidence_id],
                    explanation=(
                        f"Declared {declared_amount:.2f} EUR vs estimate {estimate_amount:.2f} EUR "
                        f"({difference * 100:.1f}% relative difference)."
                    ),
                )
            elif difference is not None and difference > 0.20 and abs(declared_amount - estimate_amount) > 250:
                add(
                    "amount_mismatch",
                    "Declared amount differs from the repair estimate",
                    weight=0.30,
                    severity="medium",
                    evidence_ids=[amount_evidence.evidence_id if amount_evidence else "", evidence.evidence_id],
                    explanation=(
                        f"Declared {declared_amount:.2f} EUR vs estimate {estimate_amount:.2f} EUR "
                        f"({difference * 100:.1f}% relative difference)."
                    ),
                )
            if declared_amount > 2 * max(estimate_amount, 1) and abs(declared_amount - estimate_amount) > 500:
                add(
                    "amount_disproportionate",
                    "Declared amount is disproportionate to the estimate",
                    weight=0.40,
                    severity="high",
                    evidence_ids=[amount_evidence.evidence_id if amount_evidence else "", evidence.evidence_id],
                    explanation=(
                        f"Declared amount is {declared_amount / max(estimate_amount, 1):.2f}x the documented "
                        f"repair estimate."
                    ),
                )
            break

    severities = [str(value) for _, value in image_evidence]
    if declared_amount is not None:
        max_severity = "none"
        order = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}
        for severity in severities:
            if order.get(severity, 0) > order[max_severity]:
                max_severity = severity
        if declared_amount >= 7500 and max_severity in {"none", "minor", "moderate"}:
            add(
                "amount_vs_severity",
                "High amount with limited visible damage",
                weight=0.22,
                severity="medium",
                evidence_ids=[amount_evidence.evidence_id if amount_evidence else ""] + [e.evidence_id for e, _ in image_evidence],
                explanation=(
                    f"Declared amount {declared_amount:.2f} EUR is high relative to the strongest visible "
                    f"damage severity '{max_severity}'."
                ),
            )

    if image_evidence and not any(severity not in {"none", "unknown", ""} for _, severity in image_evidence):
        add(
            "damage_not_visible",
            "No damage signature visible in the supplied images",
            weight=0.18,
            severity="medium",
            evidence_ids=[evidence.evidence_id for evidence, _ in image_evidence],
            explanation=(
                "All supplied images show no localized damage signature, while a repair amount is claimed. "
                "This is an evidence gap, not a fraud proof."
            ),
        )

    for entry in history:
        other_id = str(entry.get("claim_id") or "")
        if not other_id or other_id == claim.claim_id:
            continue
        other_date = parse_iso_date(entry.get("incident_date"))
        # History entries are prior by construction; a same-date entry still
        # represents a claim already present in the warehouse extract.
        is_prior = bool(incident_date and other_date and other_date <= incident_date)
        if not is_prior:
            continue
        other_policy = str(entry.get("policy_id") or "")
        other_amount = entry.get("estimated_amount_eur")
        same_policy = other_policy and claim.policy_id and other_policy == claim.policy_id
        same_amount = False
        if declared_amount is not None and other_amount is not None:
            try:
                same_amount = abs(float(other_amount) - declared_amount) <= 1.0
            except (TypeError, ValueError):
                same_amount = False
        same_date = bool(incident_date and other_date and other_date == incident_date)
        if same_policy and same_date and same_amount:
            add(
                "duplicate_claim",
                "Possible duplicate claim in history",
                weight=0.65,
                severity="high",
                evidence_ids=[amount_evidence.evidence_id if amount_evidence else ""],
                explanation=(
                    f"History contains claim {other_id} on the same policy, incident date and amount."
                ),
            )
        other_reference = _reference_of(entry, estimate_reference)
        if estimate_reference and other_reference and other_reference == estimate_reference:
            add(
                "reused_repair_document",
                "Repair estimate reused across claims",
                weight=0.32,
                severity="medium",
                evidence_ids=[reference_evidence[0][0].evidence_id] if reference_evidence else [],
                explanation=(
                    f"Estimate reference {estimate_reference} also appears in prior claim {other_id}."
                ),
            )

    lowered_description = f"{claim.description} {claim.incident_type}".lower()
    flags = [flag for flag in NARRATIVE_FLAGS if flag in lowered_description]
    if flags:
        add(
            "narrative_red_flags",
            "Suspicious narrative markers",
            weight=min(0.20, 0.06 * len(flags)),
            severity="low",
            evidence_ids=["ev-form-description"],
            explanation="Narrative contains: " + ", ".join(flags) + ".",
        )

    if declared_amount is not None and declared_amount >= 5000 and declared_amount % 500 == 0:
        add(
            "round_large_amount",
            "Round large amount",
            weight=0.08,
            severity="low",
            evidence_ids=[amount_evidence.evidence_id if amount_evidence else ""],
            explanation=f"Declared amount {declared_amount:.0f} EUR is a round figure above 5,000 EUR.",
        )

    if claim.policy and claim.policy.effective_from and incident_date:
        days = (incident_date - claim.policy.effective_from).days
        if 0 <= days <= 30:
            add(
                "policy_inception",
                "Incident shortly after policy inception",
                weight=0.10,
                severity="medium",
                evidence_ids=["ev-form-policy-reference", incident_date_evidence.evidence_id if incident_date_evidence else ""],
                explanation=f"Incident occurred {days} day(s) after the policy effective date.",
            )

    if declared_at and incident_date:
        days = (declared_at - incident_date).days
        if days > 14:
            add(
                "late_declaration",
                "Late declaration",
                weight=0.15,
                severity="medium",
                evidence_ids=[declared_at_evidence.evidence_id if declared_at_evidence else "", incident_date_evidence.evidence_id if incident_date_evidence else ""],
                explanation=f"Claim declared {days} days after the incident.",
            )

    # Documented consistency-only issues become weak signals, never proofs.
    for issue in consistency.details:
        if issue.code == "damage_not_visible" and not any(d.code == "damage_not_visible" for d in details):
            add(
                "consistency_damage_not_visible",
                "Consistency issue: damage not visible",
                weight=0.10,
                severity="low",
                evidence_ids=issue.evidence_ids,
                explanation=issue.message,
            )

    details.sort(key=lambda item: (-item.weight, item.code))
    remaining = 1.0
    for detail in details:
        remaining *= 1.0 - detail.weight
    score = round(1.0 - remaining, 3)
    missing_critical = any(
        issue.code in {"missing_repair_estimate", "missing_damage_image", "image_extraction_failed"}
        for issue in consistency.details
    )
    # With a critical piece missing, a low numeric score is not evidence of
    # low fraud risk: the correct epistemic state is "unknown", not "low".
    risk = FraudRisk.UNKNOWN if missing_critical and score < MEDIUM_THRESHOLD else _risk(score)
    signals = [
        f"{detail.code}: {detail.label} (+{detail.weight:.2f}; {detail.severity})"
        for detail in details
    ]
    return FraudAssessment(
        score=score,
        signals=signals,
        details=details,
        risk=risk,
        review_threshold=HIGH_THRESHOLD,
    )
