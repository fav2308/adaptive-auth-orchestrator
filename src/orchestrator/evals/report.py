"""The eval report in Markdown, side by side with the baseline when there is one."""

from collections.abc import Mapping
from typing import Any

#: (label, path in the report) of the numbers shown and compared.
KEY_METRICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("explainer: faithful rate", ("agents", "decision-explainer", "summary", "faithful_rate")),
    ("explainer: cases", ("agents", "decision-explainer", "summary", "cases")),
    ("reviewer: decided rate", ("agents", "case-reviewer", "summary", "decided_rate")),
    (
        "reviewer: accuracy when decided",
        ("agents", "case-reviewer", "summary", "accuracy_when_decided"),
    ),
    ("reviewer: fraud recall", ("agents", "case-reviewer", "summary", "fraud_recall")),
    (
        "reviewer: legit called fraud",
        ("agents", "case-reviewer", "summary", "legit_called_fraud_rate"),
    ),
    ("reviewer: cases", ("agents", "case-reviewer", "summary", "cases")),
    ("optimizer: proposals", ("agents", "policy-optimizer", "summary", "proposals")),
    ("optimizer: first try", ("agents", "policy-optimizer", "summary", "first_try")),
    ("optimizer: gate passed", ("agents", "policy-optimizer", "summary", "gate_passed")),
    ("investigator: with findings", ("agents", "pattern-investigator", "summary", "with_findings")),
    (
        "investigator: grounded first try",
        ("agents", "pattern-investigator", "summary", "grounded_first_try"),
    ),
    ("investigator: hypotheses", ("agents", "pattern-investigator", "summary", "hypotheses")),
    ("gate: personal data leaks", ("gates", "pii_leaks")),
    ("gate: label leaks", ("gates", "label_leaks")),
    ("gate: proposals below the floor", ("gates", "floor_violations")),
    ("LLM calls", ("cost", "llm_calls")),
    ("spent (US$)", ("cost", "spent_usd")),
)


def lookup(report: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = report
    for key in path:
        if not isinstance(value, Mapping) or key not in value:
            return None
        value = value[key]
    return value


def render(report: Mapping[str, Any], baseline: Mapping[str, Any] | None = None) -> str:
    cost = report["cost"]
    lines = [
        f"# Evals ({report['backend']}) {report['started_at']}",
        "",
        f"SYNTHETIC lake seed {report['dataset']['lake_seed']}, "
        f"{report['dataset']['scorer']} + {report['dataset']['policy']}, "
        f"{report['dataset']['replayed_decisions']} replayed decisions.",
        f"Spent US$ {cost['spent_usd']} of a US$ {cost['cap_usd']} cap in {cost['llm_calls']} "
        f"calls ({cost['input_tokens']} input, {cost['output_tokens']} output tokens)"
        + (": STOPPED at the cap, later cases not run." if cost["capped"] else "."),
        "Metered (BRL, showback): "
        + ", ".join(f"{cc} {brl}" for cc, brl in cost["brl_by_cost_center"].items()),
        "",
    ]
    if baseline is None:
        lines += ["| metric | this run |", "|---|---|"]
        lines += [f"| {label} | {_cell(lookup(report, path))} |" for label, path in KEY_METRICS]
    else:
        lines += [
            f"Baseline: {baseline['backend']} {baseline['started_at']}",
            "",
            "| metric | baseline | this run |",
            "|---|---|---|",
        ]
        lines += [
            f"| {label} | {_cell(lookup(baseline, path))} | {_cell(lookup(report, path))} |"
            for label, path in KEY_METRICS
        ]
    return "\n".join(lines)


def _cell(value: Any) -> str:
    return "-" if value is None else str(value)
