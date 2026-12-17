import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from orchestrator.adapters.policy_registry_memory import (
    DEFAULT_ACTIVE_VERSION,
    SYNTHETIC_POLICY_FILES,
    InMemoryPolicyRegistry,
    InMemoryPolicyRepository,
    load_policy_file,
    synthetic_policies,
)
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.policy import POLICY_V1
from orchestrator.domain.policy_lifecycle import (
    PolicyLifecycleError,
    PolicySet,
    PolicyStatus,
    content_hash,
)
from orchestrator.domain.sim_check import SimCheckRule

AT = datetime(2026, 12, 15, tzinfo=UTC)


def test_shipped_v1_file_matches_the_code_constant() -> None:
    by_version = {p.version: p for p in synthetic_policies()}
    assert by_version["policy-v1"] == POLICY_V1
    assert DEFAULT_ACTIVE_VERSION == "policy-v1"
    assert len(SYNTHETIC_POLICY_FILES) >= 2


def test_shipped_v2_is_a_stricter_candidate() -> None:
    v2 = {p.version: p for p in synthetic_policies()}["policy-v2"]
    login = v2.use_cases[UseCase.LOGIN]
    assert login.band_for(19).outcome is Outcome.ALLOW
    assert login.band_for(25).required_assurance is AssuranceLevel.LOW
    assert str(v2.use_cases[UseCase.PIX].high_value_from_brl) == "500.00"


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        ('on_degraded = "step_up:extreme"', "unknown assurance level"),
        ('on_degraded = "maybe"', "maybe"),
        ('surprise = 1\non_degraded = "deny"', "unknown policy fields"),
    ],
)
def test_bad_policy_files_are_rejected(tmp_path: Path, replacement: str, message: str) -> None:
    text = (
        SYNTHETIC_POLICY_FILES[0]
        .read_text()
        .replace('on_degraded = "step_up:substantial"', replacement, 1)
    )
    path = tmp_path / "p.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        load_policy_file(path)


def test_memory_registry_defaults_to_v1() -> None:
    assert InMemoryPolicyRegistry().current() == PolicySet(active=POLICY_V1)


async def test_memory_repository_runs_the_lifecycle() -> None:
    repo = InMemoryPolicyRepository()
    for p in synthetic_policies():
        assert await repo.register(p, "po", AT) is True
        assert await repo.register(p, "po", AT) is False
    assert await repo.policy_set() is None
    await repo.transition("policy-v1", PolicyStatus.ACTIVE, "po", AT)
    await repo.transition("policy-v2", PolicyStatus.SHADOW, "risk", AT)
    current = await repo.policy_set()
    assert current is not None
    assert current.shadow is not None
    assert (current.active.version, current.shadow.version) == ("policy-v1", "policy-v2")
    assert [(p.version, s) for p, s in await repo.overview()] == [
        ("policy-v1", PolicyStatus.ACTIVE),
        ("policy-v2", PolicyStatus.SHADOW),
        ("policy-v3", PolicyStatus.DRAFT),
        ("policy-v4", PolicyStatus.DRAFT),
        ("policy-v5", PolicyStatus.DRAFT),
    ]
    assert len(await repo.history()) == 7
    with pytest.raises(PolicyLifecycleError):
        await repo.transition("policy-v1", PolicyStatus.SHADOW, "po", AT)


def test_a_top_level_sim_check_is_read_and_unknown_sections_are_refused(tmp_path: Path) -> None:
    text = (
        SYNTHETIC_POLICY_FILES[0]
        .read_text()
        .replace('version = "policy-v1"', 'version = "policy-x"\n\n[sim_check]\nmax_days = 3', 1)
    )
    path = tmp_path / "p.toml"
    path.write_text(text)
    assert load_policy_file(path).sim_check == SimCheckRule(max_days=3)
    path.write_text(text.replace("[sim_check]", "[surprise]"))
    with pytest.raises(ValueError, match="unknown policy fields"):
        load_policy_file(path)


def test_policies_without_the_later_sections_keep_the_hash_they_were_registered_with() -> None:
    """content_hash leaves the later fields out when unset: no stored hash changes."""
    later = (
        "sim_check",
        "otp_suspension",
        "face_enrollment",
        "new_account_pix_limit",
        "face_instead_of_review",
        "bureau_selfie",
    )
    for policy in synthetic_policies():
        if any(getattr(policy, key) is not None for key in later):
            continue
        data = policy.model_dump(mode="json")
        for key in later:
            del data[key]
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
        assert content_hash(policy) == hashlib.sha256(canonical.encode()).hexdigest()
    # The hash policy-v1 has had since it was first registered.
    assert content_hash(POLICY_V1).startswith("e83e0217eb54")
