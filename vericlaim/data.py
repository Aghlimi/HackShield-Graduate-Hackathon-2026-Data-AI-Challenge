"""Claim/dataset ingestion, attachment resolution and policy lookup."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from .errors import ClaimValidationError
from .models import AttachmentRef, NormalizedClaim, Policy
from .utils import parse_amount, parse_datetime, parse_iso_date, sha256_file, slugify

REPO_ROOT = Path(__file__).resolve().parent.parent

IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".md", ".text", ".csv"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac"}

COVERAGE_ALIASES = {
    "collision": "collision_damage",
    "collision_damage": "collision_damage",
    "dommages collision": "collision_damage",
    "dommage collision": "collision_damage",
    "collision damage": "collision_damage",
    "theft": "theft",
    "vol": "theft",
    "glass": "glass",
    "bris de glace": "glass",
    "bris glace": "glass",
    "third_party_liability": "third_party_liability",
    "responsabilite civile": "third_party_liability",
    "responsabilité civile": "third_party_liability",
    "liability": "third_party_liability",
    "fire": "fire",
    "incendie": "fire",
    "flood": "flood",
    "inondation": "flood",
}


def media_type_for(path: str | Path, declared_type: str | None = None) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in PDF_EXTENSIONS:
        return "pdf"
    if suffix in TEXT_EXTENSIONS:
        return "text"
    if suffix in AUDIO_EXTENSIONS:
        return "audio"
    if declared_type:
        declared = declared_type.lower().strip()
        if declared in {"image", "photo", "picture"}:
            return "image"
        if declared in {"pdf", "document", "estimate", "invoice"}:
            return "pdf"
        if declared in {"audio", "recording", "voice"}:
            return "audio"
        if declared in {"text", "form"}:
            return "text"
    return "unsupported"


def normalize_coverage(value: Iterable[str] | str | None) -> list[str]:
    if value is None:
        return []
    values = [value] if isinstance(value, str) else list(value)
    normalized: list[str] = []
    for item in values:
        text = str(item).strip()
        key = text.lower()
        normalized.append(COVERAGE_ALIASES.get(key, slugify(text).replace("-", "_")))
    return list(dict.fromkeys(normalized))


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def infer_incident_type(description: str, coverage: list[str] | None = None) -> str | None:
    """Infer the event type only when the declared type is absent.

    This keeps the prototype usable on the legacy sample form, while the
    inference is written to the warnings so it stays auditable.
    """
    text = description.lower()
    if any(token in text for token in ("collision", "choc", "impact", "accident", "crash")):
        return "collision"
    if any(token in text for token in ("vol", "theft", "stolen", "volé", "vole")):
        return "theft"
    if any(token in text for token in ("bris de glace", "pare-brise", "windshield", "glass")):
        return "glass"
    if any(token in text for token in ("panne", "moteur", "engine", "mechanical", "breakdown")):
        return "mechanical_failure"
    if any(token in text for token in ("incendie", "fire", "flood", "inondation")):
        return "fire" if any(token in text for token in ("incendie", "fire")) else "flood"
    if coverage and "collision_damage" in coverage:
        return "collision"
    return None


def _claim_file_for(root: Path) -> Path:
    for name in ("claims.json", "claim.json"):
        candidate = root / name
        if candidate.exists():
            return candidate
    json_files = sorted(p for p in root.glob("*.json") if p.name not in {"policies.json", "expected-results.json"})
    if json_files:
        return json_files[0]
    raise ClaimValidationError(f"No claim JSON file found in {root}")


class Dataset:
    """A small dataset of synthetic claims plus one policy register and contract."""

    def __init__(
        self,
        root: str | Path,
        label: str | None = None,
        claims_path: Path | None = None,
        policies_path: Path | None = None,
        contract_path: Path | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.label = label or self.root.name
        self.claims_path = claims_path or _claim_file_for(self.root)
        self.policies_path = policies_path or (self.root / "policies.json")
        self.contract_path = contract_path or self._find_contract()
        self._raw_claims = self._read_claims()
        self._policies = self._read_policies()
        self._claims: list[NormalizedClaim] | None = None

    def _find_contract(self) -> Path | None:
        contract_dir = self.root / "contracts"
        if contract_dir.is_dir():
            candidates = sorted(contract_dir.glob("*.md"))
            if candidates:
                return candidates[0]
        candidates = sorted(self.root.glob("*contract*.md")) + sorted(self.root.glob("*policy*.md"))
        if candidates:
            return candidates[0]
        # The sample-claim pack intentionally contains no contract. Reuse the
        # synthetic policy contract so the demo remains complete and offline.
        fallback_dir = REPO_ROOT / "data" / "synthetic-dataset" / "contracts"
        fallback = sorted(fallback_dir.glob("*.md")) if fallback_dir.is_dir() else []
        return fallback[0] if fallback else None

    def _read_claims(self) -> list[dict[str, Any]]:
        payload = _load_json(self.claims_path)
        if isinstance(payload, dict):
            if "claims" in payload and isinstance(payload["claims"], list):
                return [dict(item) for item in payload["claims"]]
            return [dict(payload)]
        if isinstance(payload, list):
            return [dict(item) for item in payload]
        raise ClaimValidationError("Claim file must contain an object or a list of objects")

    def _read_policies(self) -> dict[str, Policy]:
        if not self.policies_path.exists():
            return {}
        payload = _load_json(self.policies_path)
        items = payload.get("policies", []) if isinstance(payload, dict) else payload
        policies: dict[str, Policy] = {}
        for item in items or []:
            policy = self._policy_from_dict(item, source_ref=str(self.policies_path))
            policies[policy.policy_id] = policy
        return policies

    @staticmethod
    def _policy_from_dict(item: dict[str, Any], source_ref: str = "") -> Policy:
        return Policy(
            policy_id=str(item.get("policy_id") or "POL-UNKNOWN"),
            product=str(item.get("product") or "auto"),
            effective_from=parse_iso_date(item.get("effective_from")),
            effective_to=parse_iso_date(item.get("effective_to")),
            coverage=normalize_coverage(item.get("coverage")),
            deductible_eur=float(item.get("deductible_eur") or 0),
            source_ref=source_ref,
        )

    def _resolve_policy(self, raw: dict[str, Any]) -> Policy | None:
        embedded = raw.get("policy")
        policy_id = raw.get("policy_id") or (embedded or {}).get("policy_id")
        register_policy = self._policies.get(str(policy_id)) if policy_id else None
        if isinstance(embedded, dict):
            merged = embedded.copy()
            if register_policy:
                for key, value in register_policy.model_dump().items():
                    merged.setdefault(key, value)
                merged["policy_id"] = register_policy.policy_id
                merged["coverage"] = merged.get("coverage") or register_policy.coverage
                merged["deductible_eur"] = merged.get("deductible_eur", register_policy.deductible_eur)
            policy = self._policy_from_dict(merged, source_ref=f"{self.claims_path.name}#/policy")
            if policy.effective_from is None and register_policy:
                policy.effective_from = register_policy.effective_from
            if policy.effective_to is None and register_policy:
                policy.effective_to = register_policy.effective_to
            return policy
        return register_policy

    def _resolve_attachments(self, raw: dict[str, Any]) -> list[AttachmentRef]:
        attachments = raw.get("attachments") or []
        resolved: list[AttachmentRef] = []
        base = self.claims_path.parent
        for index, item in enumerate(attachments):
            if isinstance(item, dict):
                rel_path = str(item.get("path") or item.get("file") or "")
                declared_type = item.get("type")
            else:
                rel_path = str(item)
                declared_type = None
            if not rel_path:
                continue
            path = Path(rel_path)
            if not path.is_absolute():
                path = (base / path).resolve()
            media_type = media_type_for(path, str(declared_type) if declared_type else None)
            exists = path.exists() and path.is_file()
            size = path.stat().st_size if exists else None
            digest = None
            error = None
            if exists:
                try:
                    digest = sha256_file(path)
                except OSError as exc:
                    error = f"attachment_unreadable: {exc}"
            else:
                error = "attachment_not_found"
            resolved.append(
                AttachmentRef(
                    path=rel_path,
                    resolved_path=str(path),
                    media_type=media_type,
                    exists=exists,
                    size_bytes=size,
                    sha256=digest,
                    declared_type=str(declared_type) if declared_type else None,
                    error=error,
                )
            )
        return resolved

    def normalize_claim(self, raw: dict[str, Any]) -> NormalizedClaim:
        errors: list[str] = []
        warnings: list[str] = []
        claim_id = str(raw.get("claim_id") or "").strip()
        if not claim_id:
            errors.append("missing_claim_id")
            claim_id = "CLM-INVALID"

        incident = raw.get("incident") or {}
        incident_date = parse_iso_date(incident.get("date") or raw.get("incident_date"))
        if incident_date is None:
            errors.append("missing_or_invalid_incident_date")

        incident_type = str(incident.get("type") or raw.get("incident_type") or "unknown").strip().lower()
        description = str(incident.get("description") or raw.get("description") or "").strip()
        inferred_type = None
        if incident_type in {"", "unknown", "none", "null"}:
            inferred_type = infer_incident_type(description)
            if inferred_type:
                incident_type = inferred_type
                warnings.append(f"incident_type_inferred:{inferred_type}")
            else:
                errors.append("missing_incident_type")
                incident_type = "unknown"

        amount = parse_amount(raw.get("estimated_amount_eur", incident.get("estimated_amount_eur")))
        if amount is None or amount <= 0:
            warnings.append("missing_or_invalid_estimated_amount")

        attachments = self._resolve_attachments(raw)
        if not attachments:
            warnings.append("no_attachments")
        for attachment in attachments:
            if not attachment.exists:
                warnings.append(f"attachment_missing:{attachment.path}")
            elif attachment.media_type == "unsupported":
                warnings.append(f"unsupported_attachment_type:{attachment.path}")
            elif attachment.error:
                warnings.append(f"attachment_error:{attachment.path}")

        policy = self._resolve_policy(raw)
        if policy is None:
            errors.append("policy_not_found")
        elif not policy.coverage:
            warnings.append("policy_has_no_coverage_list")
        if incident_type == "unknown" and policy is not None:
            inferred_type = infer_incident_type(description, policy.coverage)
            if inferred_type:
                incident_type = inferred_type
                warnings.append(f"incident_type_inferred:{inferred_type}")

        return NormalizedClaim(
            claim_id=claim_id,
            policy_id=policy.policy_id if policy else (str(raw.get("policy_id")) if raw.get("policy_id") else None),
            policy=policy,
            incident_date=incident_date,
            incident_type=incident_type,
            description=description,
            estimated_amount_eur=amount,
            declared_at=parse_datetime(raw.get("declared_at")),
            reported_by=raw.get("reported_by"),
            attachments=attachments,
            source_dataset=self.label,
            source_file=str(self.claims_path),
            contract_path=str(self.contract_path) if self.contract_path else None,
            validation_errors=errors,
            validation_warnings=warnings,
            raw=raw,
        )

    def claims(self, refresh: bool = False) -> list[NormalizedClaim]:
        if self._claims is None or refresh:
            self._claims = [self.normalize_claim(raw) for raw in self._raw_claims]
        return self._claims

    def get_claim(self, claim_id: str) -> NormalizedClaim:
        for claim in self.claims():
            if claim.claim_id == claim_id:
                return claim
        raise ClaimValidationError(f"Unknown claim_id: {claim_id}")

    def policy_map(self) -> dict[str, Policy]:
        return dict(self._policies)


def default_datasets() -> dict[str, Dataset]:
    """The reproducible in-repo datasets; no external download needed."""
    datasets: dict[str, Dataset] = {}
    synthetic = REPO_ROOT / "data" / "synthetic-dataset"
    sample = REPO_ROOT / "data" / "sample-claim"
    benchmark = REPO_ROOT / "data" / "eval-benchmark"
    if synthetic.exists():
        datasets["synthetic"] = Dataset(synthetic, label="synthetic")
    if sample.exists():
        datasets["sample"] = Dataset(sample, label="sample")
    if benchmark.exists():
        datasets["benchmark"] = Dataset(benchmark, label="benchmark")
    return datasets


def load_history(path: str | Path | None = None) -> list[dict[str, Any]]:
    history_path = Path(path) if path else REPO_ROOT / "data" / "claim-history.json"
    if not history_path.exists():
        return []
    payload = _load_json(history_path)
    if isinstance(payload, dict):
        payload = payload.get("claims", [])
    return [dict(item) for item in payload] if isinstance(payload, list) else []


def find_claim(datasets: dict[str, Dataset], claim_id: str) -> tuple[Dataset, NormalizedClaim]:
    matches: list[tuple[Dataset, NormalizedClaim]] = []
    for dataset in datasets.values():
        for claim in dataset.claims():
            if claim.claim_id == claim_id:
                matches.append((dataset, claim))
    if not matches:
        raise ClaimValidationError(f"Unknown claim_id: {claim_id}")
    if len(matches) > 1:
        # Prefer the dataset whose label is embedded in the id suffix.
        matches.sort(key=lambda pair: 0 if pair[1].source_dataset in claim_id.lower() else 1)
    return matches[0]
