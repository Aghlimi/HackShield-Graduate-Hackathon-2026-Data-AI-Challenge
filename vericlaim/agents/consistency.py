"""Consistency auditor: detects missing pieces, contradictions and weak evidence."""

from __future__ import annotations

from ..models import (
    Consistency,
    ConsistencyIssue,
    ConsistencyStatus,
    CoverageAssessment,
    CoverageStatus,
    Evidence,
    NormalizedClaim,
)
from ..utils import parse_iso_date, relative_difference


def _value(evidence: Evidence, key: str):
    return evidence.attributes.get(key)


def _find(evidences: list[Evidence], source_type: str, key: str) -> list[tuple[Evidence, object]]:
    found: list[tuple[Evidence, object]] = []
    for evidence in evidences:
        if evidence.source_type != source_type:
            continue
        value = _value(evidence, key)
        if value is not None:
            found.append((evidence, value))
    return found


def run_consistency(
    claim: NormalizedClaim,
    evidences: list[Evidence],
    coverage: CoverageAssessment,
    agent_errors: list[str] | None = None,
) -> Consistency:
    issues: list[ConsistencyIssue] = []
    agent_errors = agent_errors or []

    if coverage.status == CoverageStatus.NOT_COVERED:
        # An excluded claim is decided on the exclusion clause; collateral
        # inconsistencies are logged in the trace but must not turn a clear
        # coverage refusal into a fraud accusation.
        return Consistency(status=ConsistencyStatus.CONSISTENT, issues=[], details=[])

    incident_date_values = _find(evidences, "form", "incident_date")
    incident_date = parse_iso_date(incident_date_values[0][1]) if incident_date_values else claim.incident_date
    declared_at_values = _find(evidences, "form", "declared_at")
    declared_at = parse_iso_date(declared_at_values[0][1]) if declared_at_values else None
    declared_amount_values = _find(evidences, "form", "amount_eur")
    declared_amount = float(declared_amount_values[0][1]) if declared_amount_values else claim.estimated_amount_eur
    estimate_amounts = [(e, float(v)) for e, v in _find(evidences, "pdf", "amount_eur")]
    estimate_dates = [(e, parse_iso_date(v)) for e, v in _find(evidences, "pdf", "document_date")]
    image_severities = [(e, str(v)) for e, v in _find(evidences, "image", "severity")]

    if declared_amount is None:
        issues.append(
            ConsistencyIssue(
                code="missing_declared_amount",
                message="The claim form does not provide a usable estimated amount.",
                severity="high",
                material=False,
                evidence_ids=["ev-form-amount"],
            )
        )

    if not image_severities:
        issues.append(
            ConsistencyIssue(
                code="missing_damage_image",
                message="No usable damage photograph is available in the EvidenceStore.",
                severity="high",
                material=False,
                evidence_ids=[],
            )
        )
    if not estimate_amounts:
        issues.append(
            ConsistencyIssue(
                code="missing_repair_estimate",
                message="No repair estimate with a readable amount is available; coverage cannot be priced.",
                severity="high",
                material=False,
                evidence_ids=[],
            )
        )

    if incident_date:
        for evidence, estimate_date in estimate_dates:
            if estimate_date and estimate_date < incident_date:
                issues.append(
                    ConsistencyIssue(
                        code="estimate_before_incident",
                        message=(
                            f"The repair estimate is dated {estimate_date.isoformat()}, "
                            f"before the declared incident date {incident_date.isoformat()}."
                        ),
                        severity="high",
                        material=True,
                        evidence_ids=[evidence.evidence_id, "ev-form-incident-date"],
                    )
                )
        if declared_at and declared_at < incident_date:
            issues.append(
                ConsistencyIssue(
                    code="declaration_before_incident",
                    message=(
                        f"The claim was declared on {declared_at.isoformat()}, "
                        f"before the incident date {incident_date.isoformat()}."
                    ),
                    severity="high",
                    material=True,
                    evidence_ids=["ev-form-declared-at", "ev-form-incident-date"],
                )
            )

    if declared_amount is not None:
        for evidence, estimate_amount in estimate_amounts:
            difference = relative_difference(declared_amount, estimate_amount)
            if difference is not None and difference > 0.20 and abs(declared_amount - estimate_amount) > 250:
                issues.append(
                    ConsistencyIssue(
                        code="amount_mismatch",
                        message=(
                            f"The declared amount ({declared_amount:.2f} EUR) differs from the repair estimate "
                            f"({estimate_amount:.2f} EUR) by {difference * 100:.1f}%."
                        ),
                        severity="high" if difference > 0.5 else "medium",
                        material=True,
                        evidence_ids=["ev-form-amount", evidence.evidence_id],
                    )
                )
                break

    if image_severities and incident_date:
        visible = [severity for _, severity in image_severities if severity not in {"none", "unknown", ""}]
        if not visible and (declared_amount or 0) >= 1500:
            issues.append(
                ConsistencyIssue(
                    code="damage_not_visible",
                    message=(
                        "The supplied photographs contain no localized damage signature, "
                        "while the declared amount implies a significant repair."
                    ),
                    severity="medium",
                    material=False,
                    evidence_ids=[evidence.evidence_id for evidence, _ in image_severities],
                )
            )

    if incident_date:
        for evidence, estimate_date in estimate_dates:
            if estimate_date and (estimate_date - incident_date).days > 90:
                issues.append(
                    ConsistencyIssue(
                        code="late_repair_estimate",
                        message=(
                            f"The repair estimate is dated {(estimate_date - incident_date).days} days "
                            "after the incident, which weakens its contemporaneity."
                        ),
                        severity="low",
                        material=False,
                        evidence_ids=[evidence.evidence_id, "ev-form-incident-date"],
                    )
                )
                break

    for error in agent_errors:
        if error.startswith("image_") and not any(issue.code == "image_extraction_failed" for issue in issues):
            issues.append(
                ConsistencyIssue(
                    code="image_extraction_failed",
                    message=f"At least one image could not be used: {error}",
                    severity="high",
                    material=False,
                    evidence_ids=[],
                )
            )
        elif error.startswith("document_") and not any(issue.code == "document_extraction_failed" for issue in issues):
            issues.append(
                ConsistencyIssue(
                    code="document_extraction_failed",
                    message=f"At least one document could not be used: {error}",
                    severity="high",
                    material=False,
                    evidence_ids=[],
                )
            )

    material = any(issue.material for issue in issues)
    status = (
        ConsistencyStatus.INCONSISTENT
        if material
        else (ConsistencyStatus.AMBIGUOUS if issues else ConsistencyStatus.CONSISTENT)
    )
    return Consistency(
        status=status,
        issues=[f"{issue.code}: {issue.message}" for issue in issues],
        details=issues,
    )
