"""Pattern detectors over the lake's ``auth_events`` in DuckDB (ADR-0035).

Fixed SQL, one query per detector, every value a bound parameter. The events are read
through a projection of the visible columns only, so no detector can read ``label_*``.
"""

import statistics
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

import duckdb
from pydantic import JsonValue

from orchestrator.domain.enums import UseCase
from orchestrator.domain.patterns import (
    NEW_ACCOUNT_PIX,
    PIX_BURST,
    SHARED_DEVICE,
    SHARED_NETWORK,
    SIGNAL_SPIKE,
    Finding,
    PatternThresholds,
)
from orchestrator.ports.lake_reader import LABEL_PREFIX

TABLE = "auth_events"
#: Risk signals watched for daily spikes: name -> SQL condition on visible columns.
SIGNALS = {
    "emulator": "device_is_emulator",
    "rooted": "device_is_rooted",
    "recent_sim_change": "sim_days_since_change <= 1",
    "location_mismatch": "device_location_mismatch",
}
SIGNAL_TITLES = {
    "emulator": "emulador",
    "rooted": "aparelho com root",
    "recent_sim_change": "troca de SIM há até 1 dia",
    "location_mismatch": "localização incompatível",
}


class DuckDbPatternSource:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection
        columns = [
            str(row[0])
            for row in connection.execute(f'DESCRIBE "{TABLE}"').fetchall()
            if not str(row[0]).startswith(LABEL_PREFIX)
        ]
        self._columns = ", ".join(f'"{c}"' for c in columns)

    def scan(
        self, use_case: UseCase, start: datetime, end: datetime, thresholds: PatternThresholds
    ) -> list[Finding]:
        drafts: list[tuple[str, str, int, int, dict[str, JsonValue], list[dict[str, JsonValue]]]]
        drafts = []
        base = [use_case.value, start, end]
        drafts += self._shared(base, "device_id", thresholds.device_subjects, thresholds)
        drafts += self._shared(base, "network_id", thresholds.network_subjects, thresholds)
        if use_case is UseCase.PIX:
            drafts += self._bursts(base, thresholds)
            drafts += self._new_accounts(base, thresholds)
        drafts += self._spikes(base, thresholds)
        return [
            Finding(
                finding_id=f"F{number}",
                detector=detector,
                title=title,
                entities=entities,
                events=events,
                metrics=metrics,
                examples=tuple(examples[: thresholds.examples]),
            )
            for number, (detector, title, entities, events, metrics, examples) in enumerate(
                drafts, start=1
            )
        ]

    # -- detectors ---------------------------------------------------------------------------
    def _shared(
        self, base: list[Any], column: str, minimum: int, thresholds: PatternThresholds
    ) -> list[Any]:
        rows = self._fetch(
            f"""SELECT "{column}" AS ref,
                       COUNT(DISTINCT subject_id) AS customers,
                       COUNT(DISTINCT device_id) AS devices,
                       COUNT(*) AS events,
                       COALESCE(SUM(value_brl), 0) AS value_brl,
                       COUNT(DISTINCT subject_id)
                         FILTER (WHERE bureau_account_age_days < ?) AS new_account_customers
                FROM seen WHERE "{column}" IS NOT NULL
                GROUP BY ALL HAVING COUNT(DISTINCT subject_id) >= ?
                ORDER BY customers DESC, events DESC, ref""",  # noqa: S608 - fixed column names, bound values
            base,
            [thresholds.new_account_days, minimum],
        )
        if not rows:
            return []
        if column == "device_id":
            detector, noun = SHARED_DEVICE, "dispositivos usados"
            for row in rows:
                row.pop("devices")
        else:
            detector, noun = SHARED_NETWORK, "redes usadas"
        title = f"{len(rows)} {noun} por {minimum} ou mais clientes distintos"
        metrics: dict[str, JsonValue] = {
            "groups": len(rows),
            "max_customers": max(_int(r["customers"]) for r in rows),
            "customer_links": sum(_int(r["customers"]) for r in rows),
            "new_account_customer_links": sum(_int(r["new_account_customers"]) for r in rows),
            "value_brl": _money(sum((Decimal(str(r["value_brl"])) for r in rows), Decimal(0))),
        }
        return [(detector, title, len(rows), _events(rows), metrics, rows)]

    def _bursts(self, base: list[Any], thresholds: PatternThresholds) -> list[Any]:
        rows = self._fetch(
            f""", w AS (
                  SELECT subject_id, device_id, bureau_account_age_days,
                         COUNT(*) OVER win AS burst, SUM(value_brl) OVER win AS burst_value
                  FROM seen
                  WINDOW win AS (PARTITION BY subject_id ORDER BY occurred_at
                                 RANGE BETWEEN CURRENT ROW
                                 AND INTERVAL {int(thresholds.burst_minutes)} MINUTE FOLLOWING))
                SELECT subject_id AS ref,
                       MAX(burst) AS max_pix_in_window,
                       MAX(burst_value) AS max_value_brl_in_window,
                       COUNT(*) AS events,
                       COUNT(DISTINCT device_id) AS devices,
                       MIN(bureau_account_age_days) AS account_age_days
                FROM w GROUP BY subject_id HAVING MAX(burst) >= ?
                ORDER BY max_pix_in_window DESC, max_value_brl_in_window DESC, ref""",  # noqa: S608 - fixed column names, bound values
            base,
            [thresholds.burst_pix],
        )
        if not rows:
            return []
        title = (
            f"{len(rows)} clientes com {thresholds.burst_pix} ou mais Pix em "
            f"{thresholds.burst_minutes} minutos"
        )
        ages = [r["account_age_days"] for r in rows if r["account_age_days"] is not None]
        metrics: dict[str, JsonValue] = {
            "customers": len(rows),
            "max_pix_in_window": max(_int(r["max_pix_in_window"]) for r in rows),
            "value_brl_in_bursts": _money(
                sum((Decimal(str(r["max_value_brl_in_window"])) for r in rows), Decimal(0))
            ),
            "median_account_age_days": statistics.median(_int(a) for a in ages) if ages else None,
        }
        return [(PIX_BURST, title, len(rows), _events(rows), metrics, rows)]

    def _new_accounts(self, base: list[Any], thresholds: PatternThresholds) -> list[Any]:
        rows = self._fetch(
            """SELECT subject_id AS ref, COUNT(*) AS events, SUM(value_brl) AS value_brl,
                      MIN(bureau_account_age_days) AS account_age_days,
                      COUNT(DISTINCT device_id) AS devices
               FROM seen GROUP BY subject_id
               HAVING MIN(bureau_account_age_days) < ? AND SUM(value_brl) >= ?
               ORDER BY value_brl DESC, ref""",
            base,
            [thresholds.new_account_days, thresholds.new_account_pix_brl],
        )
        if not rows:
            return []
        title = (
            f"{len(rows)} contas com menos de {thresholds.new_account_days} dias que movimentaram "
            f"R$ {thresholds.new_account_pix_brl} ou mais em Pix"
        )
        metrics: dict[str, JsonValue] = {
            "customers": len(rows),
            "value_brl": _money(sum((Decimal(str(r["value_brl"])) for r in rows), Decimal(0))),
        }
        return [(NEW_ACCOUNT_PIX, title, len(rows), _events(rows), metrics, rows)]

    def _spikes(self, base: list[Any], thresholds: PatternThresholds) -> list[Any]:
        counts = ", ".join(
            f'COUNT(*) FILTER (WHERE {condition}) AS "{name}"'
            for name, condition in SIGNALS.items()
        )
        rows = self._fetch(
            f"""SELECT CAST(timezone('America/Sao_Paulo', occurred_at) AS DATE) AS day,
                       COUNT(*) AS events, {counts}
                FROM seen GROUP BY day ORDER BY day""",  # noqa: S608 - fixed column names, bound values
            base,
            [],
        )
        if len(rows) < 3:  # too few days for a baseline
            return []
        out = []
        for name in SIGNALS:
            series = [_int(r[name]) for r in rows]
            mean, deviation = statistics.fmean(series), statistics.pstdev(series)
            threshold = max(mean + thresholds.spike_sigma * deviation, thresholds.spike_min_events)
            spikes = [
                {"day": r["day"], "events": _int(r[name])}
                for r in rows
                if _int(r[name]) >= threshold and deviation > 0
            ]
            if not spikes:
                continue
            spikes.sort(key=lambda s: (-_int(s["events"]), str(s["day"])))
            title = (
                f"{len(spikes)} dia(s) com pico de eventos com {SIGNAL_TITLES[name]} "
                f"(média {mean:.1f} por dia)"
            )
            metrics: dict[str, JsonValue] = {
                "signal": name,
                "days_in_window": len(rows),
                "mean_per_day": round(mean, 2),
                "stdev_per_day": round(deviation, 2),
                "threshold": round(threshold, 2),
            }
            events = sum(_int(s["events"]) for s in spikes)
            out.append((SIGNAL_SPIKE, title, len(spikes), events, metrics, spikes))
        return out

    # -- plumbing ----------------------------------------------------------------------------
    def _fetch(
        self, query: str, base: list[Any], params: Sequence[Any]
    ) -> list[dict[str, JsonValue]]:
        sql = (
            f"WITH seen AS (SELECT {self._columns} FROM {TABLE} "  # noqa: S608 - fixed names
            "WHERE use_case = ? AND occurred_at >= ? AND occurred_at < ?)"
            + ("" if query.startswith(",") else " ")
            + query
        )
        cursor = self._connection.cursor()
        try:
            result = cursor.execute(sql, [*base, *params])
            names = [d[0] for d in result.description or ()]
            return [
                {name: _json(value) for name, value in zip(names, row, strict=True)}
                for row in result.fetchall()
            ]
        finally:
            cursor.close()


def _json(value: Any) -> JsonValue:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return _money(value)
    return str(value) if not hasattr(value, "isoformat") else value.isoformat()


def _int(value: JsonValue) -> int:
    return int(value) if isinstance(value, int | float | str) else 0


def _money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


def _events(rows: list[dict[str, JsonValue]]) -> int:
    return sum(_int(r["events"]) for r in rows)
