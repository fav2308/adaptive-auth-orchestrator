"""The bank is its own service: it never imports the orchestrator (ADR-0052 §1)."""

import ast
from pathlib import Path

import bank_sim

SOURCE = Path(bank_sim.__file__).parent


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_bank_sim_never_imports_the_orchestrator() -> None:
    files = list(SOURCE.rglob("*.py"))
    assert len(files) > 20
    offenders = {
        str(path.relative_to(SOURCE)): sorted(
            name for name in _imports(path) if name.split(".")[0] == "orchestrator"
        )
        for path in files
    }
    assert {k: v for k, v in offenders.items() if v} == {}


def test_the_check_catches_an_import(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text("from orchestrator.domain import cpf\nimport orchestrator\n")
    assert {"orchestrator.domain", "orchestrator"} <= _imports(sample)
