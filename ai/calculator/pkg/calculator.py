import math
import re
from collections.abc import Callable


class CalculatorError(ValueError):
    """Raised for any malformed or un-evaluable expression.

    Subclasses ValueError so existing callers/tests expecting ValueError
    for invalid input keep working.
    """


class DivisionByZeroError(CalculatorError, ZeroDivisionError):
    """Raised on division by zero.

    Subclasses both CalculatorError (hence ValueError) and
    ZeroDivisionError, so callers expecting either type catch it.
    """


_NUMBER_RE = re.compile(r"\d+(?:\.\d*)?|\.\d+", re.ASCII)
_OPERATOR_CHARS = "+-*/()"


def _tokenize(expression: str) -> list[str]:
    """Split *expression* into tokens, rejecting unknown characters.

    Previously ``re.findall`` silently dropped characters it did not
    recognise (``$``, letters, ``.`` in decimals, parentheses, ...),
    which turned invalid input into silently wrong results.
    """
    tokens: list[str] = []
    pos = 0
    while pos < len(expression):
        char = expression[pos]
        if char.isspace():
            pos += 1
            continue
        match = _NUMBER_RE.match(expression, pos)
        if match:
            tokens.append(match.group())
            pos = match.end()
            continue
        if char in _OPERATOR_CHARS:
            tokens.append(char)
            pos += 1
            continue
        raise CalculatorError(
            f"Invalid character {char!r} at position {pos}"
        )
    return tokens


class _Parser:
    """Recursive-descent parser for the grammar:

        expression := term (('+' | '-') term)*
        term       := factor (('*' | '/') factor)*
        factor     := '-' factor | primary      (unary minus)
        primary    := NUMBER | '(' expression ')'
    """

    def __init__(self, tokens: list[str]) -> None:
        self._tokens = tokens
        self._pos = 0

    def _peek(self) -> str | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _advance(self) -> str | None:
        token = self._peek()
        self._pos += 1
        return token

    def parse(self) -> float:
        value = self._parse_expression()
        leftover = self._peek()
        if leftover is not None:
            raise CalculatorError(
                f"Unexpected token {leftover!r}: "
                "expected an operator or end of expression"
            )
        return value

    def _parse_expression(self) -> float:
        value = self._parse_term()
        while self._peek() in ("+", "-"):
            operator = self._advance()
            right = self._parse_term()
            value = value + right if operator == "+" else value - right
        return value

    def _parse_term(self) -> float:
        value = self._parse_factor()
        while self._peek() in ("*", "/"):
            operator = self._advance()
            right = self._parse_factor()
            if operator == "*":
                value = value * right
            else:
                if right == 0.0:
                    raise DivisionByZeroError("Division by zero")
                value = value / right
        return value

    def _parse_factor(self) -> float:
        if self._peek() == "-":
            self._advance()
            return -self._parse_factor()
        return self._parse_primary()

    def _parse_primary(self) -> float:
        token = self._peek()
        if token is None:
            raise CalculatorError(
                "Unexpected end of expression: expected a number or '('"
            )
        if token == "(":
            self._advance()
            value = self._parse_expression()
            if self._peek() != ")":
                raise CalculatorError("Missing closing parenthesis ')'")
            self._advance()
            return value
        if _NUMBER_RE.fullmatch(token):
            self._advance()
            value = float(token)
            if not math.isfinite(value):
                raise CalculatorError(f"Number out of range: {token!r}")
            return value
        raise CalculatorError(
            f"Unexpected token {token!r}: expected a number or '('"
        )


class Calculator:
    def __init__(self) -> None:
        self.operators: dict[str, Callable[[float, float], float]] = {
            "+": lambda a, b: a + b,
            "-": lambda a, b: a - b,
            "*": lambda a, b: a * b,
            "/": lambda a, b: a / b,
        }
        self.precedence: dict[str, int] = {
            "+": 1,
            "-": 1,
            "*": 2,
            "/": 2,
        }

    def evaluate(self, expression: str) -> float | None:
        """Evaluate *expression*.

        Returns None only for an empty / whitespace-only string
        (preserved for backward compatibility with existing callers).
        Raises TypeError for non-string input and CalculatorError
        (a ValueError) for malformed expressions, invalid characters,
        unbalanced parentheses, and division by zero.
        """
        if not isinstance(expression, str):
            raise TypeError(
                f"Expression must be a string, got {type(expression).__name__}"
            )
        if not expression.strip():
            return None
        tokens = _tokenize(expression)
        result = _Parser(tokens).parse()
        if not math.isfinite(result):
            raise CalculatorError("Result is out of range (non-finite)")
        return result
