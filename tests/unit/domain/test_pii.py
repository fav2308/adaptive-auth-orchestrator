"""Personal data never reaches an LLM (rule 9). All values below are SYNTHETIC."""

import pytest
from pydantic import ValidationError

from orchestrator.domain.pii import MaskedText, find_pii, mask

SAMPLE = (
    "CPF 123.456.789-09, CNPJ 12.345.678/0001-95, e-mail maria.souza+pix@example.com.br, "
    "tel (11) 91234-5678 e +55 21 98765-4321, cartão 4111 1111 1111 1111, CEP 01310-100, "
    "conta 98765432100123."
)


def test_every_kind_is_masked_with_typed_placeholders() -> None:
    masked = mask(SAMPLE)
    assert masked.text == (
        "CPF [CPF_1], CNPJ [CNPJ_1], e-mail [EMAIL_1], "
        "tel [PHONE_1] e [PHONE_2], cartão [CARD_1], CEP [CEP_1], conta [NUMBER_1]."
    )
    assert masked.masked == {
        "CARD": 1,
        "CEP": 1,
        "CNPJ": 1,
        "CPF": 1,
        "EMAIL": 1,
        "NUMBER": 1,
        "PHONE": 2,
    }
    assert find_pii(masked.text) == []


def test_equal_values_share_a_placeholder() -> None:
    masked = mask("de 123.456.789-09 para 987.654.321-00, de novo 123.456.789-09")
    assert masked.text == "de [CPF_1] para [CPF_2], de novo [CPF_1]"


@pytest.mark.parametrize(
    "safe",
    [
        "subj-1dc2b84525e6 dev-c434d76e9346",
        "event 3fa85f64-5717-4562-b3fc-2c963f66afa6",
        "hash 0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0",
        "Pix de R$ 4800.00 em 2026-12-16T03:00:00Z, score 55, policy-v1",
        "reason codes DEVICE_SHARED_30D, VELOCITY_24H; 1234567890 (10 digits)",
    ],
)
def test_pseudonymous_and_operational_data_is_kept(safe: str) -> None:
    assert mask(safe).text == safe
    assert mask(safe).masked == {}


def test_card_needs_a_valid_checksum_but_long_numbers_are_masked_anyway() -> None:
    assert mask("4111111111111112").text == "[NUMBER_1]"  # fails Luhn: still 16 digits
    assert mask("4111-1111-1111-1111").text == "[CARD_1]"


def test_masked_text_cannot_be_built_from_raw_text() -> None:
    with pytest.raises(ValidationError, match="CPF, EMAIL"):
        MaskedText(text="CPF 123.456.789-09 e a@b.co")
    assert MaskedText(text="nada pessoal").text == "nada pessoal"
