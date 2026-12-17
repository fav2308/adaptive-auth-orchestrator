"""Pattern detectors over a small DuckDB table (ADR-0035). SYNTHETIC."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import duckdb
import pytest

from orchestrator.adapters.pattern_scan_duckdb import DuckDbPatternSource
from orchestrator.domain.enums import UseCase
from orchestrator.domain.patterns import PatternThresholds

START = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)  # 00:00 in Brasília
END = START + timedelta(days=11)
COLUMNS = (
    "event_id VARCHAR, occurred_at TIMESTAMPTZ, subject_id VARCHAR, device_id VARCHAR, "
    "use_case VARCHAR, value_brl DECIMAL(12,4), bureau_account_age_days INTEGER, "
    "network_id VARCHAR, device_is_emulator BOOLEAN, device_is_rooted BOOLEAN, "
    "sim_days_since_change INTEGER, device_location_mismatch BOOLEAN, "
    "label_is_fraud BOOLEAN, label_scenario VARCHAR"
)


class _Recorder:
    """A connection that records every SQL it runs."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self.connection = connection
        self.sql: list[str] = []

    def execute(self, sql: str, params: Any = None) -> Any:
        self.sql.append(sql)
        return self.connection.execute(sql, params)

    def cursor(self) -> "_Recorder":
        return self

    def close(self) -> None:
        """Cursors are closed after each query; the connection stays open."""


def _lake() -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    connection.execute("SET TimeZone = 'UTC'")
    connection.execute(f"CREATE TABLE auth_events ({COLUMNS})")
    rows: list[tuple[Any, ...]] = []

    def add(at: datetime, subject: str, device: str, use_case: str, **kw: Any) -> None:
        rows.append(
            (
                f"e{len(rows)}",
                at,
                subject,
                device,
                use_case,
                kw.get("value"),
                kw.get("age", 400),
                kw.get("network"),
                kw.get("emulator", False),
                False,
                None,
                False,
                True,  # every row says fraud: a detector reading it would show
                "x",
            )
        )

    day = START + timedelta(hours=12)
    for i in range(5):  # a device and a network shared by 5 customers (credit)
        add(day, f"subj-farm-{i}", "dev-farm", "credit_request", network="net-farm", age=10)
    for i in range(4):  # 4 customers: below the threshold
        add(day, f"subj-pair-{i}", "dev-pair", "credit_request", network="net-pair")
    for i in range(6):  # a young account: 6 Pix in 30 minutes, R$ 6,000
        add(day + timedelta(minutes=5 * i), "subj-mule", "dev-m", "pix", value=1000, age=5)
    for i in range(4):  # an old account, spread out
        add(day + timedelta(hours=3 * i), "subj-ok", "dev-ok", "pix", value=10)
    for d in range(11):  # 1 emulator event a day, then 15 on day 7
        for _ in range(15 if d == 7 else 1):
            add(START + timedelta(days=d, hours=1), "subj-e", "dev-e", "login", emulator=True)
    insert = "INSERT INTO auth_events VALUES (" + ", ".join("?" * 14) + ")"  # noqa: S608
    connection.executemany(insert, rows)
    return connection


@pytest.fixture
def recorder() -> _Recorder:
    return _Recorder(_lake())


def _scan(recorder: _Recorder, use_case: UseCase, **kw: Any) -> Any:
    source = DuckDbPatternSource(recorder)  # type: ignore[arg-type]
    return source.scan(use_case, START, END, PatternThresholds(**kw))


def test_shared_devices_and_networks(recorder: _Recorder) -> None:
    f1, f2 = _scan(recorder, UseCase.CREDIT_REQUEST)
    assert (f1.finding_id, f1.detector, f1.entities, f1.events) == ("F1", "shared_device", 1, 5)
    assert f1.title == "1 dispositivos usados por 5 ou mais clientes distintos"
    assert f1.examples == (
        {
            "ref": "dev-farm",
            "customers": 5,
            "events": 5,
            "value_brl": "0.00",
            "new_account_customers": 5,
        },
    )
    assert f1.metrics["new_account_customer_links"] == 5
    assert (f2.detector, f2.examples[0]["ref"], f2.examples[0]["devices"]) == (
        "shared_network",
        "net-farm",
        1,
    )
    # A threshold of 4 also catches the pair device; examples are capped.
    f1, _ = _scan(recorder, UseCase.CREDIT_REQUEST, device_subjects=4, examples=1)
    assert (f1.entities, len(f1.examples), f1.metrics["max_customers"]) == (2, 1, 5)


def test_pix_bursts_and_young_accounts(recorder: _Recorder) -> None:
    burst, young = _scan(recorder, UseCase.PIX)
    assert (burst.detector, burst.entities) == ("pix_burst", 1)
    assert burst.title == "1 clientes com 5 ou mais Pix em 60 minutos"
    assert burst.examples[0]["ref"] == "subj-mule"
    assert burst.examples[0]["max_pix_in_window"] == 6
    assert burst.metrics == {
        "customers": 1,
        "max_pix_in_window": 6,
        "value_brl_in_bursts": "6000.00",
        "median_account_age_days": 5,
    }
    assert (young.detector, young.examples[0]["value_brl"]) == ("new_account_pix", "6000.00")
    # A 20-minute window holds 5 of the 6 Pix (0, 5, ..., 20 minutes): still a burst.
    assert _scan(recorder, UseCase.PIX, burst_minutes=20)[0].metrics["max_pix_in_window"] == 5
    assert _scan(recorder, UseCase.PIX, burst_pix=7, new_account_pix_brl=Decimal(7000)) == []


def test_daily_signal_spikes(recorder: _Recorder) -> None:
    (spike,) = _scan(recorder, UseCase.LOGIN)
    assert spike.detector == "signal_spike"
    assert spike.examples == ({"day": "2026-12-08", "events": 15},)
    assert spike.metrics["signal"] == "emulator"
    assert spike.title.startswith("1 dia(s) com pico de eventos com emulador")
    assert _scan(recorder, UseCase.LOGIN, spike_min_events=16) == []
    assert _scan(recorder, UseCase.PROFILE_CHANGE) == []  # no events at all


def test_no_detector_reads_the_labels(recorder: _Recorder) -> None:
    for use_case in UseCase:
        _scan(recorder, use_case)
    queries = [q for q in recorder.sql if not q.startswith("DESCRIBE")]
    assert len(queries) > 5
    assert all("label_" not in q for q in queries)
