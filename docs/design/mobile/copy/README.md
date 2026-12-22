# Orla app copy (Phase 5, step 5.4b)

**Owner:** copywriter · **Date:** 2026-12-22 · **Status:** Draft for PM review

| File | What |
|---|---|
| [voice-and-tone.md](voice-and-tone.md) | Voice, do/don't, glossary pt-BR ↔ en-US, friction/deny/held/permission patterns, formats, brand line |
| [pt-BR.json](pt-BR.json) | Reference strings (pt-BR first) |
| [en-US.json](en-US.json) | Same keys, en-US |

**For the mobile engineer.** Both files are flat JSON (dotted keys as strings) with ICU
MessageFormat placeholders and plurals. No key is a prefix of another, so they can be loaded
flat (i18next `keySeparator: false`) or nested. Money, dates and times arrive in placeholders
already formatted by `Intl` for the locale. `a11y.*` keys are screen-reader labels only.

## Consistency check (2026-12-22)

Checked by reading, without a script (the session had no shell to run `python -m json.tool`):

| Check | pt-BR.json | en-US.json |
|---|---|---|
| Keys | 761 | 761 |
| Well-formed `"key": "value"` lines | 761 | 761 |
| Entry without a trailing comma | 1 (the last one) | 1 (the last one) |
| Key list, in order | identical | identical |
| Section anchors on the same line (`common.scam.pressure` 54, `onb.ready.cta` 171, `pix.receipt.copied` 379, `chal.why_sheet.link` 510, `a11y.demo.banner` 772, and 11 more) | yes | yes |

Keys per prefix (counted in pt-BR.json; en-US.json has the same ordered list): common 53 ·
onb 116 · login 50 · home 53 · pix 102 · credit 60 · chal 69 · sec 136 · demo 33 · show 55 ·
a11y 34 (total 761).

Before merging, the engineer should run the same check by machine, for example:
`python -c "import json;a=json.load(open('pt-BR.json'));b=json.load(open('en-US.json'));print(len(a),len(b),set(a)^set(b))"`
and expect `761 761 set()`.
