"""Port: online feature store (ADR-0015). Read by the scorer; written by materialization."""

from typing import Protocol

from orchestrator.domain.features import DeviceFeatures, FeatureSnapshot, SubjectFeatures


class FeatureStore(Protocol):
    async def subject(self, subject_id: str) -> SubjectFeatures | None:
        """Latest features of a subject, or ``None`` when unknown. Errors propagate."""
        ...

    async def device(self, device_id: str) -> DeviceFeatures | None:
        """Latest features of a device, or ``None`` when unknown. Errors propagate."""
        ...


class FeatureWriter(Protocol):
    async def load(self, snapshot: FeatureSnapshot) -> int:
        """Store every feature of the snapshot; return how many keys were written."""
        ...
