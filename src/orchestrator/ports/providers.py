"""Ports for enrichment providers (device fingerprint, bureau/KYC)."""

from typing import Protocol

from orchestrator.domain.signals import BureauSignals, DeviceSignals


class ProviderError(Exception):
    """A provider call failed. Enrichment turns it into a degraded signal (FR-2)."""


class DeviceFingerprintProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def billable_item(self) -> str: ...

    async def lookup(self, device_id: str) -> DeviceSignals:
        """Return trust attributes for the device, or raise ``ProviderError``."""
        ...


class BureauProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def billable_item(self) -> str: ...

    async def check(self, subject_id: str) -> BureauSignals:
        """Return KYC/fraud data for a pseudonymous subject, or raise ``ProviderError``."""
        ...
