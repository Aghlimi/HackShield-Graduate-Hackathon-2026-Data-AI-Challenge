"""Document specialist: PDF/text extraction with explicit failure states."""

from __future__ import annotations

import re
from pathlib import Path

from ..models import AgentStatus, AttachmentRef, Evidence, ExtractionField, NormalizedClaim
from ..utils import extract_amount, extract_iso_date, money, slugify
from .base import AgentOutcome, timed

REFERENCE_RE = re.compile(r"(?:reference|ref\.?|devis\s*n[°o]?)\s*[:\s]+([A-Z0-9][A-Z0-9._/-]{2,})", re.IGNORECASE)
ZONE_RE = re.compile(r"zone\s*[:\s]+(.+)", re.IGNORECASE)
VEHICLE_RE = re.compile(r"(?:vehicule|véhicule|vehicle)\s*[:\s]+(.+)", re.IGNORECASE)
LABELLED_DATE_RE = re.compile(r"(?:date\s+du\s+devis|date\s+devis|estimate\s+date|date)\s*[:\s]+(20\d{2}-\d{2}-\d{2})", re.IGNORECASE)


def _read_document(attachment: AttachmentRef) -> tuple[str, str]:
    path = Path(attachment.resolved_path)
    if not path.exists():
        raise FileNotFoundError(f"Attachment not found: {attachment.path}")
    if attachment.media_type == "text":
        for encoding in ("utf-8", "latin-1"):
            try:
                return path.read_text(encoding=encoding), encoding
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Unable to decode text document: {attachment.path}")
    if attachment.media_type == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover - dependency declared in pyproject
            raise RuntimeError("pypdf is required for PDF extraction") from exc
        reader = PdfReader(str(path))
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                pages.append("")
        text = "\n".join(pages).strip()
        if not text:
            raise ValueError(f"PDF has no extractable text (scan without OCR): {attachment.path}")
        return text, "pypdf"
    raise ValueError(f"Unsupported document media type: {attachment.media_type}")


def _field(name: str, value: str, evidence_id: str, source_ref: str, normalized: str | float | None) -> ExtractionField:
    return ExtractionField(
        field=name,
        value=value,
        confidence=0.99,
        source_ref=source_ref,
        evidence_id=evidence_id,
        normalized=normalized,
    )


def run_document_agent(claim: NormalizedClaim) -> AgentOutcome:
    outcome = AgentOutcome(agent="documents")
    with timed(outcome):
        documents = [a for a in claim.attachments if a.media_type in {"pdf", "text"}]
        if not documents:
            outcome.status = AgentStatus.SKIPPED
            outcome.detail = "No document attachment was supplied."
            return outcome

        evidences: list[Evidence] = []
        fields: list[ExtractionField] = []
        errors: list[str] = []
        used_slugs: dict[str, int] = {}
        amount_found = False
        analyzed = 0
        partial = False

        for attachment in documents:
            if not attachment.exists:
                errors.append(f"document_missing:{attachment.path}")
                partial = True
                continue
            try:
                text, reader = _read_document(attachment)
            except Exception as exc:
                errors.append(f"document_unreadable:{attachment.path}:{exc}")
                partial = True
                outcome.error_state = "extraction_failed"
                continue

            analyzed += 1
            stem = Path(attachment.path).stem
            base_slug = slugify(stem)
            if base_slug in used_slugs:
                used_slugs[base_slug] += 1
                base_slug = f"{base_slug}-{used_slugs[base_slug]}"
            else:
                used_slugs[base_slug] = 1
            base_id = f"ev-pdf-{base_slug}"
            source_ref = f"{attachment.path}"

            text_id = f"{base_id}-text"
            evidences.append(
                Evidence(
                    evidence_id=text_id,
                    source_type="pdf",
                    source_ref=source_ref,
                    claim=(
                        f"Document {Path(attachment.path).name} was read with {reader}; "
                        f"{len(text)} characters were extracted."
                    ),
                    confidence=1.0,
                    attributes={
                        "extracted_text": text[:1600],
                        "char_count": len(text),
                        "sha256": attachment.sha256,
                        "reader": reader,
                        "synthetic_disclaimer_present": "SYNTHETIQUE" in text.upper(),
                    },
                    agent="documents",
                )
            )

            reference_match = REFERENCE_RE.search(text)
            if reference_match:
                reference = reference_match.group(1).strip().rstrip(".,;")
                evidence_id = f"{base_id}-reference"
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id,
                        source_type="pdf",
                        source_ref=f"{source_ref}#reference",
                        claim=f"The repair document reference is {reference}.",
                        confidence=0.98,
                        attributes={"reference": reference},
                        agent="documents",
                    )
                )
                fields.append(_field("document_reference", reference, evidence_id, f"{source_ref}#reference", reference))

            amount, amount_snippet = extract_amount(text)
            if amount is not None:
                amount_found = True
                evidence_id = f"{base_id}-amount"
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id,
                        source_type="pdf",
                        source_ref=f"{source_ref}#amount",
                        claim=f"The repair estimate states a total amount of {money(amount)}.",
                        confidence=0.99,
                        attributes={"amount_eur": amount, "snippet": amount_snippet or ""},
                        agent="documents",
                    )
                )
                fields.append(_field("estimate_amount_eur", str(amount), evidence_id, f"{source_ref}#amount", amount))

            date_match = LABELLED_DATE_RE.search(text)
            document_date = None
            date_snippet = ""
            if date_match:
                document_date = extract_iso_date(date_match.group(1))
                date_snippet = date_match.group(0)
            if document_date is None:
                document_date = extract_iso_date(text)
                date_snippet = document_date.isoformat() if document_date else ""
            if document_date is not None:
                evidence_id = f"{base_id}-date"
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id,
                        source_type="pdf",
                        source_ref=f"{source_ref}#date",
                        claim=f"The repair document is dated {document_date.isoformat()}.",
                        confidence=0.97,
                        attributes={"document_date": document_date.isoformat(), "snippet": date_snippet},
                        agent="documents",
                    )
                )
                fields.append(_field("estimate_date", document_date.isoformat(), evidence_id, f"{source_ref}#date", document_date.isoformat()))

            zone_match = ZONE_RE.search(text)
            if zone_match:
                zone = zone_match.group(1).strip().splitlines()[0][:160]
                evidence_id = f"{base_id}-zone"
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id,
                        source_type="pdf",
                        source_ref=f"{source_ref}#zone",
                        claim=f"The repair estimate covers: {zone}.",
                        confidence=0.95,
                        attributes={"zone": zone},
                        agent="documents",
                    )
                )
                fields.append(_field("estimate_zone", zone, evidence_id, f"{source_ref}#zone", zone))

            vehicle_match = VEHICLE_RE.search(text)
            if vehicle_match:
                vehicle = vehicle_match.group(1).strip().splitlines()[0][:120]
                evidence_id = f"{base_id}-vehicle"
                evidences.append(
                    Evidence(
                        evidence_id=evidence_id,
                        source_type="pdf",
                        source_ref=f"{source_ref}#vehicle",
                        claim=f"The repair document identifies the vehicle as: {vehicle}.",
                        confidence=0.9,
                        attributes={"vehicle": vehicle},
                        agent="documents",
                    )
                )
                fields.append(_field("vehicle", vehicle, evidence_id, f"{source_ref}#vehicle", vehicle))

        outcome.evidences = evidences
        outcome.fields = fields
        outcome.errors = errors
        outcome.status = AgentStatus.OK if analyzed and not partial else (AgentStatus.PARTIAL if analyzed else AgentStatus.FAILED)
        if not analyzed and not outcome.error_state:
            outcome.error_state = "extraction_failed"
        outcome.detail = (
            f"Read {analyzed}/{len(documents)} document(s), extracted {len(evidences)} evidence item(s). "
            f"Repair amount found: {amount_found}."
        )
        if not amount_found:
            outcome.errors.append("document_amount_not_found")
    return outcome
