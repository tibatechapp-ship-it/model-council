"""Architecture guard: the deterministic proof kernel stays provider-free."""

import ast
from pathlib import Path

CORE_MODULES = (
    "first_order_logic.py",
    "first_order_clausification.py",
    "first_order_resolution_search.py",
    "first_order_resolution_verifier.py",
    "first_order_factoring.py",
    "first_order_equality.py",
    "first_order_model_finder.py",
    "first_order_subsumption.py",
)
FORBIDDEN_IMPORT_ROOTS = {
    "model_council.providers",
    "openai",
    "anthropic",
    "google",
    "ollama",
}


def _imported_module_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
        elif isinstance(node, ast.Call):
            function = node.func
            if (
                isinstance(function, ast.Attribute)
                and function.attr == "import_module"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                names.add(node.args[0].value)
            elif (
                isinstance(function, ast.Name)
                and function.id == "__import__"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                names.add(node.args[0].value)
    return names


def test_deterministic_first_order_kernel_has_no_model_provider_dependency():
    engine_dir = Path(__file__).parents[1] / "src" / "model_council" / "engine"
    violations: list[str] = []
    for filename in CORE_MODULES:
        tree = ast.parse((engine_dir / filename).read_text(encoding="utf-8"))
        for imported in _imported_module_names(tree):
            if any(
                imported == forbidden or imported.startswith(forbidden + ".")
                for forbidden in FORBIDDEN_IMPORT_ROOTS
            ):
                violations.append(f"{filename}: {imported}")
    assert not violations, (
        "The deterministic proof kernel must remain provider-independent: "
        + ", ".join(sorted(violations))
    )
