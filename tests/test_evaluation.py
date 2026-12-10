from __future__ import annotations

from pathlib import Path

from vericlaim.data import REPO_ROOT
from vericlaim.evaluation import evaluate_dataset, render_markdown


def test_official_evaluation_writes_artefacts(tmp_path: Path):
    report = evaluate_dataset(
        REPO_ROOT / "data" / "synthetic-dataset",
        label="test-official",
        output_dir=tmp_path,
        write=True,
    )
    assert report.case_count == 4
    assert report.metrics["decision_accuracy"] == 1.0
    assert report.metrics["route_accuracy"] == 1.0
    assert report.metrics["citation_validity_rate"] == 1.0
    assert report.metrics["per_100k"]["claims"] == 100_000
    assert report.metrics["per_100k"]["automatic"] == 50_000
    assert (tmp_path / "test-official-evaluation.json").exists()
    markdown = (tmp_path / "test-official-evaluation.md").read_text(encoding="utf-8")
    assert "Per 100,000 claims" in markdown
    assert render_markdown(report).startswith("# VeriClaim evaluation")
