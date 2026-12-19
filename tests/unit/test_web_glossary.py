"""The dashboard's en-US reason-code glossary covers exactly the platform's codes (ADR-0040)."""

import re
from pathlib import Path

from orchestrator.domain.explanation import REASON_GLOSSARY

WEB_GLOSSARY = Path(__file__).parents[2] / "web" / "src" / "i18n" / "reason-codes.ts"


def test_every_reason_code_has_an_english_text_and_no_other() -> None:
    source = WEB_GLOSSARY.read_text(encoding="utf-8")
    body = source.split("REASON_CODES_EN_US", 1)[1].split("};", 1)[0]
    web_codes = set(re.findall(r"^\s{2}([A-Z][A-Z0-9_]+):", body, flags=re.MULTILINE))
    assert web_codes == set(REASON_GLOSSARY)
