from types import SimpleNamespace

import pytest
from backend.capability_orchestration import capability_decide
from backend.tools.calculator import arithmetic_tool, calculate_arithmetic
from backend.tools.executor import ToolExecutor
from backend.tools.registry import registry
from backend.tools.schemas import ToolCall


@pytest.mark.parametrize(("expression", "exact"), [
    ("0.1 + 0.2", "3/10"),
    ("(2 + 3) * -4 / .5", "-40"),
    ("0.00000000000000000001", "1/100000000000000000000"),
    # SG-0492: integer powers and modulo are supported (exact).
    ("2 ** 9", "512"),
    ("17 % 5", "2"),
])


def test_calculator_preserves_exact_decimal_values(expression, exact):
    assert calculate_arithmetic(expression)["exact_result"] == exact


@pytest.mark.parametrize("expression", ["2 ** 101", "2 ** 1.5", "3 // 2", "1 / 0", "1 +", "[1]", "1" * 161])
def test_calculator_rejects_unsupported_or_invalid_expressions(expression):
    with pytest.raises(ValueError):
        calculate_arithmetic(expression)


@pytest.mark.asyncio
async def test_registered_calculator_returns_result_and_reports_errors():
    executor = ToolExecutor(registry)
    for expression, error in (("1 + 2", False), ("1 / 0", True)):
        result = await executor.execute(ToolCall(
            id="check-calculation",
            name="calculate_arithmetic",
            arguments={"expression": expression},
        ))
        assert result.is_error is error
        if error:
            assert "cannot divide by zero" in result.content
        else:
            assert result.data == {"expression": expression, "exact_result": "3"}


def test_direct_arithmetic_question_offers_calculator():
    guidance = SimpleNamespace(mode="factual")
    decision = capability_decide("What is 0.1 + 0.2?", registry.get_enabled(), guidance)
    assert decision.filtered_tools == [arithmetic_tool]
    assert decision.tool_requirement == "required"
    assert capability_decide("What is the capital of France?", registry.get_enabled(), guidance).filtered_tools == []
    assert capability_decide("What is March 3/4?", registry.get_enabled(), guidance).filtered_tools == []
