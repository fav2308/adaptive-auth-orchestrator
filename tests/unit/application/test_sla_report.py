"""Provider SLA report (ADR-0030, step 3) over a hand-built SYNTHETIC lake."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from orchestrator.adapters.sla_catalog_file import shipped_sla_catalogs
from orchestrator.application.sla_report import SlaLine, build_report, render_markdown
from orchestrator.cli import main
from orchestrator.infra.lake import open_lake
from tests.factories import make_event
from tests.unit.application.test_provider_calls import _lake as _exported_lake
from tests.unit.application.test_provider_calls import _runtime

DEC = datetime(2026, 12, 2, tzinfo=UTC)
NOV = datetime(2026, 11, 20, tzinfo=UTC)
CATALOGS = shipped_sla_catalogs()


def _calls(provider: str, service: str, at: datetime, *spec: tuple[int, str, int]) -> list[Any]:
    """``spec``: (count, status, latency_ms) groups of calls, a minute apart."""
    rows = []
    for count, status, latency in spec:
        for _ in range(count):
            rows.append(
                {
                    "called_at": at + timedelta(minutes=len(rows)),
                    "provider": provider,
                    "service": service,
                    "status": status,
                    "latency_ms": latency,
                }
            )
    return rows


def _lake(
    root: Path, calls: list[Any], costs: Sequence[tuple[datetime, str, str, str]] = ()
) -> Path:
    (root / "provider_calls").mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(calls), root / "provider_calls" / "part.parquet")
    if costs:
        (root / "cost_events").mkdir()
        table = pa.table(
            {
                "occurred_at": [c[0] for c in costs],
                "provider": [c[1] for c in costs],
                "item": [c[2] for c in costs],
                "cost_brl": pa.array([Decimal(c[3]) for c in costs], pa.decimal128(12, 4)),
            }
        )
        pq.write_table(table, root / "cost_events" / "part.parquet")
    return root


def _standard_lake(root: Path) -> Path:
    calls = [
        # 98% available: a breach, and the 0.99 tier (25% credit) applies.
        *_calls("device-sim", "device_lookup", DEC, (196, "ok", 40), (2, "timeout", 100),
                (2, "error", 0)),
        # Always up, but slower than the contracted p95.
        *_calls("bureau-sim", "bureau_check", DEC, (150, "ok", 90)),
        # Below the factor's minimum success rate too.
        *_calls("otp-sim", "otp_sms", DEC, (110, "ok", 800), (10, "error", 5)),
        # Too few calls to judge.
        *_calls("otp-sim", "otp_whatsapp", DEC, (50, "error", 5)),
        # A provider the catalog has no contract with.
        *_calls("bureau-real", "bureau_check", DEC, (120, "ok", 10)),
        # Before the first catalog was valid.
        *_calls("device-sim", "device_lookup", NOV, (100, "ok", 40)),
    ]  # fmt: skip
    costs = [
        (DEC, "device-sim", "device_lookup", "12.5000"),
        (DEC + timedelta(days=3), "device-sim", "device_lookup", "7.5000"),
        (DEC, "bureau-sim", "bureau_check", "52.5000"),
        (NOV, "device-sim", "device_lookup", "9.0000"),
    ]
    return _lake(root, calls, costs)


def _line(lines: list[SlaLine], month: str, provider: str, service: str) -> SlaLine:
    return next(x for x in lines if (x.month, x.provider, x.service) == (month, provider, service))


def test_breaches_and_estimated_credits(tmp_path: Path) -> None:
    report = build_report(open_lake(_standard_lake(tmp_path)), CATALOGS)
    device = _line(report.lines, "2026-12", "device-sim", "device_lookup")
    assert (device.calls, device.ok, device.timeouts, device.errors) == (200, 196, 2, 2)
    assert device.availability == Decimal("0.9800")
    assert device.timeout_rate == Decimal("0.0100")  # exactly 1%: not a breach
    assert device.p95_ms == 40
    assert device.breaches == ["availability 98.00% < 99.90%"]
    assert device.spend_brl == Decimal("20.0000")
    assert device.credit_rate == Decimal("0.25")
    assert device.estimated_credit_brl == Decimal("5.0000")
    assert device.sla_version == "synthetic-sla-2026-12"

    bureau = _line(report.lines, "2026-12", "bureau-sim", "bureau_check")
    assert bureau.availability == 1
    assert bureau.breaches == ["p95 90 ms > 80 ms"]
    assert bureau.estimated_credit_brl == 0  # met availability: no credit

    sms = _line(report.lines, "2026-12", "otp-sim", "otp_sms")
    assert sms.breaches == ["availability 91.67% < 99.50%", "success 91.67% < 93.00%"]
    assert sms.spend_brl == 0 and sms.estimated_credit_brl == 0  # nothing billed in the lake

    whatsapp = _line(report.lines, "2026-12", "otp-sim", "otp_whatsapp")
    assert not whatsapp.judged and whatsapp.breaches == [] and whatsapp.credit_rate == 0
    assert whatsapp.p95_ms is None  # only errors: no latency

    real = _line(report.lines, "2026-12", "bureau-real", "bureau_check")
    assert real.contract is None and not real.judged

    november = _line(report.lines, "2026-11", "device-sim", "device_lookup")
    assert november.sla_version is None and november.contract is None

    assert report.breaches == 4
    assert report.estimated_credit_brl == Decimal("5.0000")
    assert report.start == NOV
    text = render_markdown(report)
    assert "**4 breaches.**" in text
    assert "R$ 5.0000" in text
    assert "not judged (sample)" in text and "no contract" in text
    assert "synthetic-sla-2026-12: 99.50%, p95 1500, p99 2000, success 93%" in text


def test_slow_tail_and_timeouts(tmp_path: Path) -> None:
    calls = _calls("sim-swap-sim", "sim_swap_check", DEC, (95, "ok", 30), (5, "timeout", 70))
    costs = [(DEC, "sim-swap-sim", "sim_swap_check", "4.0000")]
    [line] = build_report(open_lake(_lake(tmp_path, calls, costs)), CATALOGS).lines
    assert line.breaches == [
        "availability 95.00% < 99.00%",
        "p99 70 ms > 60 ms",
        "timeouts 5.00% > 1%",
    ]
    assert line.credit_rate == Decimal("0.10")  # 95% is not below the 0.95 tier
    assert line.estimated_credit_brl == Decimal("0.4000")


def test_a_month_and_a_named_contract(tmp_path: Path) -> None:
    lake = open_lake(_standard_lake(tmp_path))
    report = build_report(lake, CATALOGS, month="2026-11", sla_version="synthetic-sla-2026-12")
    [november] = report.lines
    assert november.judged and november.breaches == []
    assert "**Every judged contract met.**" in render_markdown(report)
    with pytest.raises(ValueError, match="unknown SLA version"):
        build_report(lake, CATALOGS, sla_version="sla-v9")
    with pytest.raises(ValueError, match="for 2027-01"):
        build_report(lake, CATALOGS, month="2027-01")


def test_a_lake_without_provider_calls(tmp_path: Path) -> None:
    (tmp_path / "cost_events").mkdir()
    pq.write_table(pa.table({"item": ["x"]}), tmp_path / "cost_events" / "part.parquet")
    with pytest.raises(ValueError, match="no provider calls in the lake"):
        build_report(open_lake(tmp_path), CATALOGS)


async def test_from_exported_decisions(tmp_path: Path) -> None:
    runtime = _runtime()
    await runtime.decisions.decide(make_event())
    report = build_report(await _exported_lake(runtime, tmp_path), CATALOGS, min_calls=1)
    services = {(x.provider, x.service) for x in report.lines}
    assert {("device-sim", "device_lookup"), ("bureau-sim", "bureau_check")} <= services
    device = _line(report.lines, report.lines[0].month, "device-sim", "device_lookup")
    assert device.judged and device.spend_brl > 0


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = _standard_lake(tmp_path / "lake")
    out = tmp_path / "sla.json"
    args = ["providers", "sla-report", "--lake", str(lake)]
    assert main([*args, "--json", str(out)]) == 0
    assert "# Provider SLA report" in capsys.readouterr().out
    assert len(json.loads(out.read_text())["lines"]) == 6

    assert main([*args, "--fail-on-breach"]) == 2
    captured = capsys.readouterr()
    assert "**4 breaches.**" in captured.out
    assert "alert: 4 SLA breaches" in captured.err

    met = [*args, "--month", "2026-11", "--sla-version", "synthetic-sla-2026-12"]
    assert main([*met, "--fail-on-breach"]) == 0
    capsys.readouterr()
    assert main([*args, "--sla-version", "nope"]) == 1
    assert "unknown SLA version" in capsys.readouterr().err


def test_cli_without_a_lake(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["providers", "sla-report", "--lake", str(tmp_path / "none")]) == 1
    assert "no lake" in capsys.readouterr().err
