"""`patterns scan` and `patterns investigate`: arguments, the detectors on a real lake."""

from pathlib import Path

import pytest

from orchestrator import cli


def test_scan_a_generated_lake(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = tmp_path / "lake"
    gen = ["lake", "generate", "--out", str(lake), "--events", "3000", "--subjects", "200"]
    assert cli.main([*gen, "--days", "10", "--end-date", "2026-12-15", "--fraud-rate", "0.1"]) == 0
    capsys.readouterr()
    assert cli.main(["patterns", "scan", "--use-case", "pix", "--lake", str(lake)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("pix: 2026-12-06 .. 2026-12-17, ")
    assert cli.main(["patterns", "scan", "--use-case", "pix", "--lake", str(lake), "--days", "0"])
    assert "--days" in capsys.readouterr().err


def test_investigate_needs_an_llm(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "llm_client", lambda settings: None)
    args = ["patterns", "investigate", "--use-case", "pix", "--by", "a", "--lake", str(tmp_path)]
    assert cli.main(args) == 1
    assert "AAO_LLM_BACKEND" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["patterns", "investigate", "--use-case", "pix"])  # --by is required
