"""Safety and correctness tests for the symbolic math adapter."""
import pytest

from model_council.tools.symbolic_math import SymbolicMathAdapter, SymbolicMathError


@pytest.fixture
def math_adapter():
    return SymbolicMathAdapter()


def test_symbolic_simplification_uses_exact_algebra(math_adapter):
    result = math_adapter.simplify(
        "(x**2 - 1) / (x - 1)", symbols=("x",)
    )
    assert result.output == "x + 1"
    assert result.assurance == "symbolic_computation_not_formal_proof"


def test_symbolic_differentiation(math_adapter):
    result = math_adapter.differentiate(
        "x**3 + 2*x", variable="x", symbols=("x",)
    )
    assert result.output == "3*x**2 + 2"


def test_symbolic_identity_check_is_explicitly_not_a_formal_proof(math_adapter):
    result = math_adapter.verify_identity(
        "sin(x)**2 + cos(x)**2", "1", symbols=("x",)
    )
    assert result.output == "identity_simplified_to_zero"
    assert result.assurance == "symbolic_computation_not_formal_proof"


def test_symbolic_solver_and_exact_substitution(math_adapter):
    roots = math_adapter.solve_equation(
        "x**2 - 4", variable="x", symbols=("x",)
    )
    evaluated = math_adapter.evaluate(
        "x**2 + 1", symbols=("x",), substitutions={"x": 3}
    )
    assert roots.output == "[-2, 2]"
    assert evaluated.output == "10"


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os')",
        "x.__class__",
        "open('secrets.txt')",
        "[x for x in (1, 2)]",
        "x[0]",
    ],
)
def test_parser_rejects_unsafe_python_syntax(math_adapter, expression):
    with pytest.raises(SymbolicMathError):
        math_adapter.simplify(expression, symbols=("x",))


def test_parser_rejects_undeclared_symbols_and_large_exponents(math_adapter):
    with pytest.raises(SymbolicMathError, match="Undeclared symbol"):
        math_adapter.simplify("x + y", symbols=("x",))
    with pytest.raises(SymbolicMathError, match="exponent"):
        math_adapter.simplify("x**101", symbols=("x",))


def test_differentiation_variable_must_be_declared(math_adapter):
    with pytest.raises(SymbolicMathError, match="must be declared"):
        math_adapter.differentiate("x**2", variable="x", symbols=())


def test_non_identity_is_reported_as_not_proven(math_adapter):
    result = math_adapter.verify_identity("x", "x + 1", symbols=("x",))
    assert result.output.startswith("not_proven_equal_by_simplifier")


def test_symbol_names_cannot_shadow_functions(math_adapter):
    with pytest.raises(SymbolicMathError, match="reserved symbol"):
        math_adapter.simplify("sin + 1", symbols=("sin",))


def test_exact_constants_and_finite_numeric_inputs(math_adapter):
    assert math_adapter.simplify("sin(pi / 2)").output == "1"
    with pytest.raises(SymbolicMathError, match="finite"):
        math_adapter.simplify("1e309")
    with pytest.raises(SymbolicMathError, match="finite"):
        math_adapter.evaluate(
            "x + 1", symbols=("x",), substitutions={"x": float("inf")}
        )
