"""QA 5.7b: ``security_floor`` only for the floor alone; every other mapping as before."""

from collections.abc import Iterable
from itertools import combinations

import pytest

from bank_sim.domain.why import CODES, FLOOR_APPLIED, PRIORITY, WhyCategory, why_category

#: Every code the table knows, the floor, and codes it does not know.
_KNOWN = sorted({code for codes in CODES.values() for code in codes} | {FLOOR_APPLIED})
UNIVERSE: tuple[str, ...] = (*_KNOWN, "UNKNOWN_CODE", "SECURITY_FLOOR_APPLIED_X")


def _before_5_7b(reason_codes: Iterable[str], *, binding: bool = False) -> WhyCategory:
    """The mapping as merged in 5.7 (no ``security_floor``): the oracle."""
    codes = frozenset(reason_codes)
    for category in PRIORITY:
        if codes & CODES[category]:
            if binding and category not in (
                WhyCategory.PROTECTION_MODE,
                WhyCategory.RECENT_CHANGE,
            ):
                return WhyCategory.NEW_DEVICE
            return category
    return WhyCategory.NEW_DEVICE if binding else WhyCategory.PROTECTION_MODE


def _sets(max_size: int) -> list[tuple[str, ...]]:
    return [c for n in range(max_size + 1) for c in combinations(UNIVERSE, n)]


@pytest.mark.parametrize("binding", [False, True])
def test_only_the_floor_alone_changes_category(binding: bool) -> None:
    changed = []
    for codes in _sets(3):
        got = why_category(codes, binding=binding)
        if got is not _before_5_7b(codes, binding=binding):
            changed.append((codes, got))
    expected = [] if binding else [((FLOOR_APPLIED,), WhyCategory.SECURITY_FLOOR)]
    assert changed == expected


def test_the_floor_alone_is_security_floor_whatever_the_repetition_or_order() -> None:
    assert why_category([FLOOR_APPLIED, FLOOR_APPLIED]) is WhyCategory.SECURITY_FLOOR
    assert why_category(iter([FLOOR_APPLIED])) is WhyCategory.SECURITY_FLOOR
    assert why_category([FLOOR_APPLIED], binding=True) is WhyCategory.NEW_DEVICE
    # Case and near-misses are unknown codes: protection mode, never the routine sentence.
    assert why_category(["security_floor_applied"]) is WhyCategory.PROTECTION_MODE
    assert why_category(["SECURITY_FLOOR_APPLIED "]) is WhyCategory.PROTECTION_MODE


def test_security_floor_is_never_reached_with_another_code() -> None:
    for codes in _sets(3):
        if why_category(codes) is WhyCategory.SECURITY_FLOOR:
            assert frozenset(codes) == {FLOOR_APPLIED}
