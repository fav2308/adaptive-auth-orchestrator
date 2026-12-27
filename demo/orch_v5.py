"""The demo video's orchestrator: memory mode, with policy-v5 active.

Memory mode serves policy-v1 only, so this builds the same runtime with an in-memory policy
registry whose active policy is policy-v5 (the one the Phase 5 app is tested against). Demo
only: it changes no product code. Run: uvicorn demo.orch_v5:app (see demo/record.mjs).
"""

from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.bootstrap import build_runtime
from orchestrator.config import get_settings
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.main import create_app

_policy = load_policy_file(POLICIES_DIR / "policy-v5.toml")
app = create_app(
    build_runtime(get_settings(), policies=InMemoryPolicyRegistry(PolicySet(active=_policy)))
)
