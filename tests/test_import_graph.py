"""Phase 9 import-graph / forbidden-dependency matrix (MODULE_DEPENDENCIES.md)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def _module_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
            found.add(node.module)
    return found


def _assert_forbidden(path: Path, *forbidden_prefixes: str) -> None:
    imports = _module_imports(path)
    for prefix in forbidden_prefixes:
        for name in imports:
            if name == prefix or name.startswith(prefix + "."):
                pytest.fail(f"{path.relative_to(ROOT)} imports forbidden {name!r}")


def test_engine_forbids_concrete_adapters_gateway_and_eval() -> None:
    path = SRC / "core" / "engine.py"
    _assert_forbidden(
        path,
        "environments.adapters",
        "environments.mock_env",
        "environments.topology",
        "core.gateway",
        "modules.evaluation",
        "modules.planning",
        "modules.memory",
    )


def test_memory_forbids_environment_and_gateway() -> None:
    for path in (SRC / "modules" / "memory").glob("*.py"):
        _assert_forbidden(path, "environments", "core.gateway")


def test_observer_forbids_gateway_and_file_io_symbols() -> None:
    path = SRC / "modules" / "behavior" / "observer.py"
    _assert_forbidden(path, "core.gateway", "environments")
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "open":
                pytest.fail("BehaviorObserver must not call open()")
            if isinstance(func, ast.Attribute) and func.attr in {
                "write_text",
                "write_bytes",
                "open",
            }:
                pytest.fail(f"BehaviorObserver must not call {func.attr}()")


def test_planning_forbids_environment_imports() -> None:
    for path in (SRC / "modules" / "planning").glob("*.py"):
        _assert_forbidden(path, "environments")


def test_level0_policy_file_never_imports_gateway() -> None:
    path = SRC / "modules" / "planning" / "mock_policy.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    # Level0BaselinePolicy class body must not import gateway; module may for MockLLM.
    class_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Level0BaselinePolicy"
    )
    for node in ast.walk(class_node):
        if isinstance(node, ast.ImportFrom) and node.module and "gateway" in node.module:
            pytest.fail("Level0BaselinePolicy must not import gateway")


def test_evaluation_outside_engine_and_cognition() -> None:
    for rel in (
        "core/engine.py",
        "modules/memory/mock_memory.py",
        "modules/planning/mock_policy.py",
        "modules/behavior/observer.py",
    ):
        _assert_forbidden(SRC / rel, "modules.evaluation")


def test_replay_forbids_gateway_and_planning_modules() -> None:
    path = SRC / "modules" / "replay" / "replay_engine.py"
    _assert_forbidden(path, "core.gateway", "modules.planning")


def test_cli_imports_only_controller_and_config() -> None:
    path = ROOT / "run_simulation.py"
    imports = _module_imports(path)
    forbidden = {
        name
        for name in imports
        if name.startswith(
            (
                "core.engine",
                "core.gateway",
                "modules.",
                "environments.",
            )
        )
    }
    assert not forbidden, f"CLI has unexpected imports: {sorted(forbidden)}"
    assert "core.controller" in imports or any(
        n.startswith("core.controller") for n in imports
    )


def test_config_does_not_import_schemas_models() -> None:
    """config may share SCHEMA_VERSION via constants only — not schemas models."""
    path = SRC / "core" / "config.py"
    imports = _module_imports(path)
    assert "core.schemas" not in imports
    assert "schemas" not in imports


def test_constants_is_schema_version_authority() -> None:
    from core import config, constants, schemas

    assert config.SCHEMA_VERSION is constants.SCHEMA_VERSION
    assert schemas.SCHEMA_VERSION is constants.SCHEMA_VERSION
