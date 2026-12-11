# calculator/main.py

import sys

from pkg.calculator import Calculator, CalculatorError
from pkg.render import format_json_output

USAGE = (
    "Calculator App\n"
    'Usage: python main.py "<expression>"\n'
    'Example: python main.py "3 + 5"'
)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code:

    0 = success, 1 = evaluation/rendering error, 2 = usage error.
    Errors and usage go to stderr, results to stdout.
    """
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(USAGE, file=sys.stderr)
        return 2

    # Join with a space (not '') so `main.py 3 5` stays "3 5" (invalid)
    # instead of being mangled into "35", and the echoed expression
    # matches what the user typed.
    calculator = Calculator()
    try:
        expression = " ".join(args)
        result = calculator.evaluate(expression)
        if result is None:
            print(
                "Error: Expression is empty or contains only whitespace.",
                file=sys.stderr,
            )
            return 1
        print(format_json_output(expression, result))
        return 0
    except CalculatorError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except (ValueError, TypeError, ZeroDivisionError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
