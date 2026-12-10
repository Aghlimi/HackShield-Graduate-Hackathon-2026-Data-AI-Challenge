from __future__ import annotations

from vericlaim.cli import main


def test_cli_process_json(tmp_path, capsys):
    code = main(["process", "CLM-SYN-001", "--json", "--output", str(tmp_path)])
    assert code == 0
    output = capsys.readouterr().out
    assert '"claim_id": "CLM-SYN-001"' in output
    assert '"decision": "covered"' in output


def test_cli_validate(capsys):
    code = main(["validate"])
    assert code == 0
    output = capsys.readouterr().out
    assert "5 EvidenceStores validate" in output
