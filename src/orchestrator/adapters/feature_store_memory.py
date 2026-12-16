"""In-memory feature store for tests and local runs without Redis."""

from orchestrator.domain.features import DeviceFeatures, FeatureSnapshot, SubjectFeatures


class InMemoryFeatureStore:
    """Holds the latest snapshot; loading replaces it whole."""

    def __init__(self) -> None:
        self._subjects: dict[str, SubjectFeatures] = {}
        self._devices: dict[str, DeviceFeatures] = {}

    async def subject(self, subject_id: str) -> SubjectFeatures | None:
        return self._subjects.get(subject_id)

    async def device(self, device_id: str) -> DeviceFeatures | None:
        return self._devices.get(device_id)

    async def load(self, snapshot: FeatureSnapshot) -> int:
        self._subjects = {s.subject_id: s for s in snapshot.subjects}
        self._devices = {d.device_id: d for d in snapshot.devices}
        return len(self._subjects) + len(self._devices)
