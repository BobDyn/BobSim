"""Check dependency direction in function bodies as well as at module scope."""

import ast
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RETIRED = {"common", "engines", "simulations", "optimization", "visualization"}


def python_sources(layer: str):
    for directory, subdirs, files in os.walk(ROOT / layer):
        excluded = {"Build", "dist", "__pycache__", "node_modules", "user_data", "generated_results"}
        if Path(directory) != ROOT / "bobsim":
            excluded.add("build")
        subdirs[:] = sorted(set(subdirs) - excluded)
        for filename in sorted(files):
            if filename.endswith(".py"):
                yield Path(directory) / filename


@pytest.mark.parametrize("layer", ["bobsim", "app"])
def test_import_direction(layer: str) -> None:
    violations = []
    for source in python_sources(layer):
        path = source.relative_to(ROOT)
        forbidden = set(RETIRED)
        if layer == "bobsim":
            forbidden.add("app")
            if path.parts[1] in {"build", "vehicle", "results", "plotting", "reporting"}:
                forbidden.update(
                    {"bobsim.analyses", "bobsim.interfaces", "bobsim.optimization", "bobsim.visualization"}
                )
            if path.parts[1] in {"analyses", "interfaces"}:
                forbidden.add("bobsim.optimization")
        for node in ast.walk(ast.parse(source.read_bytes(), filename=str(path))):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                prefix = node.module
                if node.level:
                    if node.level >= len(path.parts):
                        continue
                    prefix = ".".join((*path.parts[: -node.level], prefix))
                modules = [f"{prefix}.{alias.name}" for alias in node.names]
            else:
                continue
            for module in modules:
                if any(module == name or module.startswith(name + ".") for name in forbidden):
                    violations.append(f"{path}:{node.lineno} imports {module}")
    assert not violations, "\n".join(violations)
