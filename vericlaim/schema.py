"""JSON-schema compatibility gate for the public EvidenceStore contract."""

from __future__ import annotations

import json
from pathlib import Path

from .data import REPO_ROOT
from .models import EvidenceStore

CONTRACT_PATH = REPO_ROOT / "contracts" / "evidence-store.schema.json"


def validate_store_against_contract(store: EvidenceStore, schema_path: str | Path | None = None) -> None:
    """Raise jsonschema.ValidationError when the store drifts from the contract."""
    try:
        import jsonschema
    except ImportError as exc:  # pragma: no cover - dev dependency
        raise RuntimeError("jsonschema is required for contract validation") from exc

    path = Path(schema_path) if schema_path else CONTRACT_PATH
    schema = json.loads(path.read_text(encoding="utf-8"))
    payload = store.model_dump(mode="json")
    # The contract intentionally allows additional properties; the store keeps
    # richer audit data while remaining a valid superset.
    jsonschema.validate(instance=payload, schema=schema)
