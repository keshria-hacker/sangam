"""Verify bounded arithmetic locally, with exact rational results.

Supports ordinary decimal numbers, parentheses, and ``+``, ``-``,
``*``, ``/``, ``**`` (integer exponent only, SG-0492) and ``%``
(exact rational modulo, SG-0492). ``//`` stays rejected: floor
division of decimals has no single exact-rational reading.
"""

import ast
import operator
import re
from fractions import Fraction

from .schemas import ToolDefinition

_OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}

# SG-0492: power is bounded — an unbounded exponent turns a short
# expression into an arbitrarily large exact result.
_MAX_EXPONENT = 100


def _calculate(node: ast.AST, source: str) -> Fraction:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(ast.get_source_segment(source, node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _calculate(node.operand, source)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATIONS:
        return _OPERATIONS[type(node.op)](_calculate(node.left, source), _calculate(node.right, source))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
        exponent = _calculate(node.right, source)
        if exponent.denominator != 1 or abs(exponent.numerator) > _MAX_EXPONENT:
            raise ValueError("Use an integer exponent between -100 and 100.")
        return _calculate(node.left, source) ** exponent.numerator
    raise ValueError("Use decimal numbers, parentheses, and +, -, *, /, **, or %.")


def calculate_arithmetic(expression: str) -> dict[str, str]:
    source = expression.strip()
    if len(source) > 160 or not re.fullmatch(r"[0-9.+*/() \t%\-]+", source):
        raise ValueError("Enter at most 160 characters of ordinary arithmetic.")
    try:
        parsed = ast.parse(source, mode="eval")
        value = _calculate(parsed.body, source)
    except SyntaxError as error:
        raise ValueError("Enter a valid arithmetic expression.") from error
    except ZeroDivisionError as error:
        raise ValueError("Division by zero is undefined.") from error
    return {"expression": source, "exact_result": str(value)}


arithmetic_tool = ToolDefinition(
    name="calculate_arithmetic",
    description=(
        "Verify important arithmetic before reporting a result. "
        "Accepts ordinary decimal numbers, parentheses, addition, subtraction, multiplication, division, "
        "integer powers (exponent between -100 and 100), and modulo. "
        "The result is exact and may be a fraction."
    ),
    parameters={
        "type": "object",
        "properties": {"expression": {"type": "string", "maxLength": 160}},
        "required": ["expression"],
        "additionalProperties": False,
    },
    handler=calculate_arithmetic,
)
