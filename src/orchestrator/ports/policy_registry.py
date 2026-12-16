"""Ports: the policies in force (active, plus an optional shadow) and their lifecycle.

``current`` is synchronous on purpose: it runs in the decision's critical path, so
implementations answer from memory (the Postgres registry is refreshed in the background).
"""

from datetime import datetime
from typing import Protocol

from orchestrator.domain.policy import Policy
from orchestrator.domain.policy_lifecycle import PolicySet, PolicyStatus


class PolicyRegistry(Protocol):
    def current(self) -> PolicySet:
        """The active policy and the shadow one, read together."""
        ...


class PolicyDrafts(Protocol):
    """What the policy optimizer may do with the lifecycle: read it and register drafts.

    Deliberately without ``transition``: shadowing and activation stay with a human
    (``policies shadow|activate --approved-by``).
    """

    async def register(self, policy: Policy, approved_by: str, at: datetime) -> bool:
        """Register a new version as draft; ``False`` if already registered identically."""
        ...

    async def overview(self) -> list[tuple[Policy, PolicyStatus]]: ...
