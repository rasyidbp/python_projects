# calculator/tests.py

import io
import json
import math
import unittest
from contextlib import redirect_stderr, redirect_stdout

from main import main
from pkg.calculator import Calculator, CalculatorError, DivisionByZeroError
from pkg.render import format_json_output


class TestCalculator(unittest.TestCase):
    def setUp(self) -> None:
        self.calculator = Calculator()

    # --- original tests (preserved) ---
    def test_addition(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 + 5"), 8)

    def test_subtraction(self) -> None:
        self.assertEqual(self.calculator.evaluate("10 - 4"), 6)

    def test_multiplication(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 * 4"), 12)

    def test_division(self) -> None:
        self.assertEqual(self.calculator.evaluate("10 / 2"), 5)

    def test_nested_expression(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 * 4 + 5"), 17)

    def test_complex_expression(self) -> None:
        self.assertEqual(self.calculator.evaluate("2 * 3 - 8 / 2 + 5"), 7)

    def test_empty_expression(self) -> None:
        self.assertIsNone(self.calculator.evaluate(""))

    def test_invalid_operator(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("$ 3 5")

    def test_not_enough_operands(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("+ 3")

    # --- decimals (previously broken: "3.5+2" raised) ---
    def test_decimal_addition(self) -> None:
        self.assertEqual(self.calculator.evaluate("3.5 + 1.5"), 5.0)

    def test_leading_decimal_point(self) -> None:
        self.assertEqual(self.calculator.evaluate(".5 * 2"), 1.0)

    def test_trailing_decimal_point(self) -> None:
        self.assertEqual(self.calculator.evaluate("5. + 1"), 6.0)

    def test_non_integer_division(self) -> None:
        self.assertAlmostEqual(self.calculator.evaluate("10 / 3"), 10 / 3)

    # --- parentheses (previously silently ignored) ---
    def test_parentheses(self) -> None:
        self.assertEqual(self.calculator.evaluate("(3 + 5) * 2"), 16)

    def test_nested_parentheses(self) -> None:
        self.assertEqual(self.calculator.evaluate("((2 + 3) * (4 - 1))"), 15)

    def test_parentheses_with_precedence(self) -> None:
        self.assertEqual(self.calculator.evaluate("2 * (3 + 4) - 1"), 13)

    # --- unary minus (previously raised) ---
    def test_unary_minus_at_start(self) -> None:
        self.assertEqual(self.calculator.evaluate("-3 + 5"), 2)

    def test_unary_minus_after_operator(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 * -2"), -6)

    def test_double_negative(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 - -2"), 5)

    def test_unary_minus_before_parentheses(self) -> None:
        self.assertEqual(self.calculator.evaluate("-(3 + 2)"), -5)

    def test_negative_result(self) -> None:
        self.assertEqual(self.calculator.evaluate("3 - 10"), -7)

    # --- precedence / associativity ---
    def test_left_associativity_subtraction(self) -> None:
        self.assertEqual(self.calculator.evaluate("10 - 4 - 3"), 3)

    def test_left_associativity_division(self) -> None:
        self.assertEqual(self.calculator.evaluate("100 / 10 / 2"), 5)

    def test_no_spaces(self) -> None:
        self.assertEqual(self.calculator.evaluate("3+5*2"), 13)

    def test_single_number(self) -> None:
        self.assertEqual(self.calculator.evaluate("42"), 42)

    def test_whitespace_only_returns_none(self) -> None:
        self.assertIsNone(self.calculator.evaluate("   \t  "))

    # --- division by zero ---
    def test_division_by_zero(self) -> None:
        with self.assertRaises(DivisionByZeroError):
            self.calculator.evaluate("10 / 0")

    def test_division_by_zero_is_value_and_zero_division_error(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("10 / 0")
        with self.assertRaises(ZeroDivisionError):
            self.calculator.evaluate("10 / 0")

    def test_division_by_computed_zero(self) -> None:
        with self.assertRaises(DivisionByZeroError):
            self.calculator.evaluate("10 / (5 - 5)")

    # --- invalid characters must not be silently dropped ---
    def test_invalid_character_letter(self) -> None:
        with self.assertRaises(CalculatorError):
            self.calculator.evaluate("3a + 5")

    def test_invalid_character_percent(self) -> None:
        with self.assertRaises(CalculatorError):
            self.calculator.evaluate("10 % 3")

    def test_only_invalid_character(self) -> None:
        with self.assertRaises(CalculatorError):
            self.calculator.evaluate("$")

    def test_non_ascii_digit_rejected(self) -> None:
        with self.assertRaises(CalculatorError):
            self.calculator.evaluate("\u0663")

    # --- malformed expressions ---
    def test_trailing_operator(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("3 +")

    def test_leading_binary_operator(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("* 3")

    def test_consecutive_binary_operators(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("3 + * 5")

    def test_two_numbers_without_operator(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("3 5")

    def test_only_operator(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("+")

    def test_empty_parentheses(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("()")

    def test_unbalanced_open_paren(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("(3 + 5")

    def test_unbalanced_close_paren(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("3 + 5)")

    def test_implicit_multiplication_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.calculator.evaluate("2(3 + 1)")

    # --- type / range errors ---
    def test_non_string_input(self) -> None:
        with self.assertRaises(TypeError):
            self.calculator.evaluate(None)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.calculator.evaluate(123)  # type: ignore[arg-type]

    def test_overflow_result_rejected(self) -> None:
        with self.assertRaises(CalculatorError):
            self.calculator.evaluate("9" * 400 + " * 9" * 10)


class TestRender(unittest.TestCase):
    def test_integer_result_rendered_as_int(self) -> None:
        data = json.loads(format_json_output("3 + 5", 8.0))
        self.assertEqual(data, {"expression": "3 + 5", "result": 8})
        self.assertIsInstance(data["result"], int)

    def test_float_result_preserved(self) -> None:
        data = json.loads(format_json_output("10 / 4", 2.5))
        self.assertEqual(data["result"], 2.5)

    def test_non_finite_result_rejected(self) -> None:
        for bad in (math.inf, -math.inf, math.nan):
            with self.assertRaises(ValueError):
                format_json_output("1 / 0", bad)

    def test_non_numeric_result_rejected(self) -> None:
        with self.assertRaises(TypeError):
            format_json_output("3 + 5", "8")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            format_json_output("3 + 5", True)  # type: ignore[arg-type]

    def test_non_string_expression_rejected(self) -> None:
        with self.assertRaises(TypeError):
            format_json_output(123, 8.0)  # type: ignore[arg-type]


class TestMain(unittest.TestCase):
    def run_main(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_success(self) -> None:
        code, out, err = self.run_main(["3 + 5"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"expression": "3 + 5", "result": 8})
        self.assertEqual(err, "")

    def test_args_joined_with_spaces(self) -> None:
        # Regression: ''.join turned ["3", "5"] into "35".
        code, out, err = self.run_main(["3", "+", "5"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["result"], 8)

    def test_no_args_is_usage_error(self) -> None:
        code, out, err = self.run_main([])
        self.assertEqual(code, 2)
        self.assertIn("Usage:", err)
        self.assertEqual(out, "")

    def test_empty_expression_error(self) -> None:
        code, out, err = self.run_main(["   "])
        self.assertEqual(code, 1)
        self.assertIn("Error:", err)
        self.assertEqual(out, "")

    def test_invalid_expression_error(self) -> None:
        code, out, err = self.run_main(["3 $ 5"])
        self.assertEqual(code, 1)
        self.assertIn("Error:", err)
        self.assertEqual(out, "")

    def test_division_by_zero_error(self) -> None:
        code, out, err = self.run_main(["10 / 0"])
        self.assertEqual(code, 1)
        self.assertIn("Division by zero", err)
        self.assertEqual(out, "")

    def test_non_string_argv_error(self) -> None:
        code, out, err = self.run_main([3, 5])
        self.assertEqual(code, 1)
        self.assertIn("Error:", err)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
