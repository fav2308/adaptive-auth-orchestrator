"""Langfuse over its public HTTP API (ADR-0037): self-hosted, optional, masked text only.

One agent run is one Langfuse trace; each LLM call is a generation in it. Sent with the
ingestion endpoint (``POST /api/public/ingestion``, basic auth with the project's keys).
``purge`` deletes traces older than the retention (30 days), because automatic retention is
not part of the open-source self-hosted edition.
"""

from datetime import datetime
from typing import Any

import httpx

from orchestrator.ports.llm_tracer import LlmTrace

#: Traces listed per page and deleted per request when purging.
PAGE_SIZE = 100
#: Pages read per purge at most (10,000 traces): run it again for more.
MAX_PAGES = 100


class LangfuseError(RuntimeError):
    """Langfuse refused or did not answer."""


class LangfuseTracer:
    def __init__(
        self,
        host: str,
        public_key: str,
        secret_key: str,
        *,
        timeout_s: float = 2.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.host = host.rstrip("/")
        self._auth = (public_key, secret_key)
        self._timeout_s = timeout_s
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        # One short-lived client per call: nothing to close at shutdown (calls are rare and
        # out of band).
        return httpx.AsyncClient(
            base_url=self.host, auth=self._auth, timeout=self._timeout_s, transport=self._transport
        )

    async def record(self, trace: LlmTrace) -> None:
        async with self._client() as client:
            response = await client.post(
                "/api/public/ingestion", json={"batch": ingestion_batch(trace)}
            )
        _check(response)
        errors = response.json().get("errors") or []
        if errors:
            msg = f"Langfuse rejected {len(errors)} event(s): {errors[0]}"
            raise LangfuseError(msg)

    async def purge(self, older_than: datetime) -> int:
        """Delete the traces started before ``older_than``; returns how many were asked."""
        ids: list[str] = []
        async with self._client() as client:
            for page in range(1, MAX_PAGES + 1):
                response = await client.get(
                    "/api/public/traces",
                    params={
                        "page": page,
                        "limit": PAGE_SIZE,
                        "toTimestamp": older_than.isoformat(),
                    },
                )
                _check(response)
                body = response.json()
                ids += [str(t["id"]) for t in body.get("data", [])]
                if page >= int(body.get("meta", {}).get("totalPages", 0)):
                    break
            for start in range(0, len(ids), PAGE_SIZE):
                response = await client.request(
                    "DELETE",
                    "/api/public/traces",
                    json={"traceIds": ids[start : start + PAGE_SIZE]},
                )
                _check(response)
        return len(ids)


def ingestion_batch(trace: LlmTrace) -> list[dict[str, Any]]:
    """A trace (idempotent upsert by id) and one generation for the call."""
    stamp = trace.ended_at.isoformat()
    metadata = {
        "consumer_id": trace.context.consumer_id,
        "cost_center": trace.context.cost_center,
        "business_unit": trace.context.business_unit,
        "use_case": trace.context.use_case.value,
    }
    usage = {
        "input": sum(a.input_tokens for a in trace.attempts),
        "output": sum(a.output_tokens for a in trace.attempts),
        "cache_read_input_tokens": sum(a.cache_read_tokens for a in trace.attempts),
        "cache_creation_input_tokens": sum(a.cache_write_tokens for a in trace.attempts),
    }
    return [
        {
            "id": f"{trace.call_id}-trace",
            "timestamp": stamp,
            "type": "trace-create",
            "body": {
                "id": str(trace.trace_id),
                "timestamp": trace.started_at.isoformat(),
                "name": trace.purpose,
                "metadata": metadata,
                "tags": [trace.purpose, trace.context.use_case.value],
            },
        },
        {
            "id": f"{trace.call_id}-generation",
            "timestamp": stamp,
            "type": "generation-create",
            "body": {
                "id": str(trace.call_id),
                "traceId": str(trace.trace_id),
                "name": trace.purpose,
                "startTime": trace.started_at.isoformat(),
                "endTime": stamp,
                "model": trace.answered_by or trace.requested_model,
                "modelParameters": {"effort": trace.effort},
                "input": [{"role": role, "content": text} for role, text in trace.input],
                "output": trace.output,
                "usageDetails": usage,
                "metadata": {
                    **metadata,
                    "requested_model": trace.requested_model,
                    "stop_reason": trace.stop_reason,
                    "attempts": [a.model for a in trace.attempts],
                    "cost_brl": str(trace.cost_brl),
                },
                "level": "ERROR" if trace.error else "DEFAULT",
                "statusMessage": trace.error,
            },
        },
    ]


def _check(response: httpx.Response) -> None:
    if response.is_error:
        msg = f"Langfuse answered {response.status_code} to {response.request.url.path}"
        raise LangfuseError(msg)
