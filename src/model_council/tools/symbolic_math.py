"""Safe-syntax symbolic mathematics adapter backed by optional SymPy.

This is an algebraic computation aid, not a formal proof checker. Expressions
are parsed through a strict Python-AST allowlist; eval/exec/sympify are never
used on caller-provided strings.
"""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Any


class SymbolicMathError(ValueError):
    """Raised when an expression is invalid or outside the safe grammar."""


@dataclass(frozen=True)
class SymbolicResult:
    operation: str
    input_expressions: tuple[str, ...]
    output: str
    engine: str = "sympy"
    assurance: str = "symbolic_computation_not_formal_proof"


class SymbolicMathAdapter:
    """Small allowlisted interface for exact symbolic calculations."""

    _FUNCTION_NAMES = frozenset(
        {
            "sin", "cos", "tan", "asin", "acos", "atan",
            "exp", "log", "sqrt", "abs", "pi", "E",
        }
    )
    _BINARY_OPERATORS: dict[type[ast.operator], str] = {
        ast.Add: "__add__",
        ast.Sub: "__sub__",
        ast.Mult: "__mul__",
        ast.Div: "__truediv__",
        ast.Pow: "__pow__",
    }
    _UNARY_OPERATORS: dict[type[ast.unaryop], str] = {
        ast.UAdd: "__pos__",
        ast.USub: "__neg__",
    }
    _MAX_EXPRESSION_LENGTH = 2000
    _MAX_AST_NODES = 200
    _MAX_LITERAL_EXPONENT = 100

    def __init__(self) -> None:
        try:
            import sympy as sp
        except ImportError as exc:
            raise RuntimeError(
                "Symbolic math requires the optional dependency: "
                "pip install 'model-council[math]'"
            ) from exc
        self._sp = sp
        self._functions = {
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "asin": sp.asin,
            "acos": sp.acos,
            "atan": sp.atan,
            "exp": sp.exp,
            "log": sp.log,
            "sqrt": sp.sqrt,
            "abs": sp.Abs,
        }

    @property
    def version(self) -> str:
        """Return the exact SymPy version used for this computation."""
        return str(self._sp.__version__)

    def _symbols(self, names: tuple[str, ...]) -> dict[str, Any]:
        if len(names) > 40 or len(set(names)) != len(names):
            raise SymbolicMathError("Declare at most 40 unique symbol names.")
        for name in names:
            if (
                not isinstance(name, str)
                or not name.isidentifier()
                or name.startswith("_")
                or name in self._FUNCTION_NAMES
            ):
                raise SymbolicMathError(f"Invalid or reserved symbol name: {name!r}")
        return {name: self._sp.Symbol(name) for name in names}

    def _parse(self, expression: str, symbols: tuple[str, ...]) -> Any:
        if not isinstance(expression, str) or not expression.strip():
            raise SymbolicMathError("Expression must be a non-empty string.")
        if len(expression) > self._MAX_EXPRESSION_LENGTH:
            raise SymbolicMathError("Expression exceeds the length limit.")
        symbol_map = self._symbols(symbols)
        try:
            root = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise SymbolicMathError("Expression syntax is invalid.") from exc
        nodes = list(ast.walk(root))
        if len(nodes) > self._MAX_AST_NODES:
            raise SymbolicMathError("Expression exceeds the syntax complexity limit.")

        def visit(node: ast.AST) -> Any:
            if isinstance(node, ast.Expression):
                return visit(node.body)
            if isinstance(node, ast.Constant):
                if isinstance(node.value, bool) or not isinstance(
                    node.value, (int, float)
                ):
                    raise SymbolicMathError("Only numeric constants are allowed.")
                if isinstance(node.value, float) and not math.isfinite(node.value):
                    raise SymbolicMathError("Numeric constants must be finite.")
                return self._sp.Rational(str(node.value))
            if isinstance(node, ast.Name):
                if node.id == "pi":
                    return self._sp.pi
                if node.id == "E":
                    return self._sp.E
                if node.id not in symbol_map:
                    raise SymbolicMathError(
                        f"Undeclared symbol or unsupported name: {node.id}"
                    )
                return symbol_map[node.id]
            if isinstance(node, ast.BinOp):
                method_name = self._BINARY_OPERATORS.get(type(node.op))
                if method_name is None:
                    raise SymbolicMathError("Unsupported binary operator.")
                if isinstance(node.op, ast.Pow) and isinstance(
                    node.right, ast.Constant
                ):
                    exponent = node.right.value
                    if (
                        isinstance(exponent, bool)
                        or not isinstance(exponent, (int, float))
                        or abs(exponent) > self._MAX_LITERAL_EXPONENT
                    ):
                        raise SymbolicMathError("Literal exponent exceeds the limit.")
                left = visit(node.left)
                right = visit(node.right)
                if isinstance(node.op, ast.Pow) and right.is_number:
                    if (
                        right.is_integer is True
                        and abs(int(right)) > self._MAX_LITERAL_EXPONENT
                    ):
                        raise SymbolicMathError("Literal exponent exceeds the limit.")
                return getattr(left, method_name)(right)
            if isinstance(node, ast.UnaryOp):
                method_name = self._UNARY_OPERATORS.get(type(node.op))
                if method_name is None:
                    raise SymbolicMathError("Unsupported unary operator.")
                return getattr(visit(node.operand), method_name)()
            if isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name):
                    raise SymbolicMathError(
                        "Only direct allowlisted function calls are allowed."
                    )
                function = self._functions.get(node.func.id)
                if function is None or node.keywords or len(node.args) != 1:
                    raise SymbolicMathError(
                        "Unsupported function or function arguments."
                    )
                return function(visit(node.args[0]))
            raise SymbolicMathError(
                f"Unsupported expression syntax: {type(node).__name__}"
            )

        try:
            return visit(root)
        except (ArithmeticError, TypeError, ValueError) as exc:
            if isinstance(exc, SymbolicMathError):
                raise
            raise SymbolicMathError(
                "Expression could not be evaluated symbolically."
            ) from exc

    @staticmethod
    def _render(value: Any) -> str:
        return str(value)

    def simplify(
        self, expression: str, *, symbols: tuple[str, ...] = ()
    ) -> SymbolicResult:
        value = self._parse(expression, symbols)
        return SymbolicResult(
            operation="simplify",
            input_expressions=(expression,),
            output=self._render(self._sp.simplify(value)),
        )

    def differentiate(
        self,
        expression: str,
        *,
        variable: str,
        symbols: tuple[str, ...],
    ) -> SymbolicResult:
        if variable not in symbols:
            raise SymbolicMathError("Differentiation variable must be declared.")
        value = self._parse(expression, symbols)
        derivative = self._sp.diff(value, self._sp.Symbol(variable))
        return SymbolicResult(
            operation="differentiate",
            input_expressions=(expression,),
            output=self._render(derivative),
        )

    def verify_identity(
        self,
        left: str,
        right: str,
        *,
        symbols: tuple[str, ...] = (),
    ) -> SymbolicResult:
        lhs = self._parse(left, symbols)
        rhs = self._parse(right, symbols)
        difference = self._sp.simplify(lhs - rhs)
        proven_by_simplifier = difference == 0
        return SymbolicResult(
            operation="symbolic_identity_check",
            input_expressions=(left, right),
            output=(
                "identity_simplified_to_zero"
                if proven_by_simplifier
                else "not_proven_equal_by_simplifier; difference=" + str(difference)
            ),
        )

    def solve_equation(
        self,
        expression_equals_zero: str,
        *,
        variable: str,
        symbols: tuple[str, ...],
    ) -> SymbolicResult:
        if variable not in symbols:
            raise SymbolicMathError("Equation variable must be declared.")
        expression = self._parse(expression_equals_zero, symbols)
        roots = self._sp.solve(expression, self._sp.Symbol(variable))
        return SymbolicResult(
            operation="solve_equation_equals_zero",
            input_expressions=(expression_equals_zero,),
            output=self._render(roots),
        )

    def evaluate(
        self,
        expression: str,
        *,
        symbols: tuple[str, ...],
        substitutions: dict[str, int | float],
    ) -> SymbolicResult:
        unknown = set(substitutions) - set(symbols)
        if unknown:
            raise SymbolicMathError(
                f"Substitution contains undeclared symbols: {sorted(unknown)}"
            )
        value = self._parse(expression, symbols)
        exact_substitutions = {}
        for name, number in substitutions.items():
            if isinstance(number, bool) or not isinstance(number, (int, float)):
                raise SymbolicMathError("Substitutions must be numeric values.")
            if isinstance(number, float) and not math.isfinite(number):
                raise SymbolicMathError("Substitutions must be finite numeric values.")
            exact_substitutions[self._sp.Symbol(name)] = self._sp.Rational(str(number))
        if len(exact_substitutions) != len(substitutions):
            raise SymbolicMathError("Substitutions must be finite numeric values.")
        evaluated = self._sp.simplify(value.subs(exact_substitutions))
        return SymbolicResult(
            operation="exact_substitution",
            input_expressions=(expression,),
            output=self._render(evaluated),
        )
