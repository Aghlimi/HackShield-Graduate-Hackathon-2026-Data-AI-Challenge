from __future__ import annotations

import json

import pytest

from vericlaim.data import Dataset, REPO_ROOT
from vericlaim.orchestrator import Orchestrator


@pytest.fixture(scope="session")
def synthetic_dataset() -> Dataset:
    return Dataset(REPO_ROOT / "data" / "synthetic-dataset", label="synthetic")


@pytest.fixture(scope="session")
def sample_dataset() -> Dataset:
    return Dataset(REPO_ROOT / "data" / "sample-claim", label="sample")


@pytest.fixture(scope="session")
def benchmark_dataset() -> Dataset:
    return Dataset(REPO_ROOT / "data" / "eval-benchmark", label="eval-benchmark")


@pytest.fixture(scope="session")
def holdout_dataset() -> Dataset:
    return Dataset(REPO_ROOT / "data" / "holdout-benchmark", label="holdout-benchmark")


@pytest.fixture(scope="session")
def official_expected() -> dict[str, dict]:
    payload = json.loads((REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json").read_text())
    return {item["claim_id"]: item for item in payload}


@pytest.fixture(scope="session")
def orchestrator(tmp_path_factory) -> Orchestrator:
    return Orchestrator(output_dir=tmp_path_factory.mktemp("decisions"))


@pytest.fixture(scope="session")
def bundles(orchestrator, synthetic_dataset) -> dict:
    return {claim.claim_id: orchestrator.run(claim, persist=False) for claim in synthetic_dataset.claims()}


@pytest.fixture(scope="session")
def sample_bundle(orchestrator, sample_dataset):
    claim = sample_dataset.claims()[0]
    return orchestrator.run(claim, persist=False)
