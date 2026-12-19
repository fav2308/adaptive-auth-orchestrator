"""CPF rules (ADR-0051). Every CPF here is SYNTHETIC."""

import pytest

from orchestrator.domain.cpf import (
    InvalidCpfError,
    check_digits,
    format_cpf,
    is_cpf,
    mask_cpf,
    parse_cpf,
    synthetic_cpf,
)

VALID = synthetic_cpf(1)


def test_check_digits_of_a_known_synthetic_base() -> None:
    # 123.456.789-09 is the classic textbook example of the rule.
    assert check_digits("123456789") == "09"


@pytest.mark.parametrize("text", [VALID, format_cpf(VALID), f"  {format_cpf(VALID)} "])
def test_parse_accepts_digits_or_the_usual_layout(text: str) -> None:
    assert parse_cpf(text) == VALID


@pytest.mark.parametrize(
    "text",
    [
        "",
        "123",
        "1234567890",
        "123456789012",
        "123.456.789/09",
        "abc.def.ghi-jk",
        "123456789-10",
        "111.111.111-11",
        "00000000000",
    ],
)
def test_parse_rejects_anything_else(text: str) -> None:
    with pytest.raises(InvalidCpfError) as caught:
        parse_cpf(text)
    assert caught.value.code == "INVALID_CUSTOMER_DOCUMENT"
    assert text.strip() not in caught.value.message or not text.strip()


def test_is_cpf() -> None:
    assert is_cpf(VALID)
    assert not is_cpf("123.456.789-10")


def test_mask_hides_the_first_three_and_the_check_digits() -> None:
    assert mask_cpf("12345678909") == "***.456.789-**"
    assert format_cpf("12345678909") == "123.456.789-09"


def test_synthetic_cpfs_are_valid_and_distinct() -> None:
    made = {synthetic_cpf(seed) for seed in range(500)}
    assert len(made) == 500
    assert all(is_cpf(cpf) for cpf in made)
