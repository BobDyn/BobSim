"""Check imports in function bodies as well as at module scope."""

import ast
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN: dict[str, set[str]] = {
    "app": set(),
    "common": {"app", "simulations", "optimization", "visualization"},
    "engines": {"app", "simulations", "optimization", "visualization"},
    "simulations": {"app", "optimization"},
    "optimization": {"app"},
    "visualization": {"app"},
}


def python_sources(layer: str):
    for directory, subdirs, files in os.walk(ROOT / layer):
        excluded = {"build", "Build", "dist", "__pycache__", "node_modules", "user_data", "generated_results"}
        if Path(directory) == ROOT / "engines":
            excluded.add("boblib")  # Separate repository with its own import checks.
        subdirs[:] = sorted(set(subdirs) - excluded)
        for filename in sorted(files):
            if filename.endswith(".py"):
                yield Path(directory) / filename


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_import_direction(layer: str) -> None:
    violations = []
    for source in python_sources(layer):
        path = source.relative_to(ROOT)
        for node in ast.walk(ast.parse(source.read_bytes(), filename=str(path))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                modules = [node.module]
                if node.module == "engines":
                    modules.extend(f"engines.{alias.name}" for alias in node.names)
            else:
                continue
            for module in modules:
                if module.split(".")[0] in FORBIDDEN[layer] or module.startswith(("engines.kinpy", "engines.dynpy")):
                    violations.append(f"{path}:{node.lineno} imports {module}")
    assert not violations, "\n".join(violations)
