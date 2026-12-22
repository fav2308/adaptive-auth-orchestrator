"""Ports for enrichment providers (device fingerprint, bureau/KYC, carrier SIM check)."""

from typing import Protocol, runtime_checkable

from orchestrator.domain.demo_directives import DemoDirective
from orchestrator.domain.factor_results import FaceEnrollment
from orchestrator.domain.signals import BureauSignals, DeviceSignals
from orchestrator.domain.sim_check import SimSignal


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


@runtime_checkable
class SteerableDeviceProvider(Protocol):
    """A device simulator that applies demo scenario directives (ADR-0052 §3).

    Only simulators implement it: a real adapter never reads a scenario, so the enricher
    calls its plain ``lookup``.
    """

    async def lookup_steered(self, device_id: str, directive: DemoDirective) -> DeviceSignals:
        """``lookup``, then the directive applied (it can only add risk)."""
        ...


class BureauProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def billable_item(self) -> str: ...

    async def check(self, subject_id: str) -> BureauSignals:
        """Return KYC/fraud data for a pseudonymous subject, or raise ``ProviderError``."""
        ...


class SimSwapProvider(Protocol):
    """Carrier SIM-change check for the subject's registered number (ADR-0026)."""

    @property
    def name(self) -> str: ...

    @property
    def billable_item(self) -> str: ...

    async def last_change(self, subject_id: str) -> SimSignal:
        """When the SIM behind the subject's number last changed, or raise ``ProviderError``."""
        ...


@runtime_checkable
class SteerableSimSwapProvider(Protocol):
    """A carrier SIM simulator that applies demo scenario directives (ADR-0052 §3)."""

    async def last_change_steered(self, subject_id: str, directive: DemoDirective) -> SimSignal:
        """``last_change``, then the directive applied (a change can only become more recent)."""
        ...


class FaceEnrollmentProvider(Protocol):
    """Whether the subject has a face enrolled for 1:1 match (ADR-0027), and whether onboarding
    checked it against the face bureau (ADR-0031). Free lookup."""

    @property
    def name(self) -> str: ...

    async def enrollment(self, subject_id: str) -> FaceEnrollment:
        """The subject's enrollment and its provenance, or raise ``ProviderError``."""
        ...
