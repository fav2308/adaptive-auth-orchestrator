"""Port: the policies in force (active, plus an optional shadow).

``current`` is synchronous on purpose: it runs in the decision's critical path, so
implementations answer from memory (the Postgres registry is refreshed in the background).
"""

from typing import Protocol

from orchestrator.domain.policy_lifecycle import PolicySet


class PolicyRegistry(Protocol):
    def current(self) -> PolicySet:
        """The active policy and the shadow one, read together."""
        ...
