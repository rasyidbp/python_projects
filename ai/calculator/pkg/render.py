# calculator/pkg/render.py

import json
import math


def format_json_output(expression: str, result: float, indent: int = 2) -> str:
    if not isinstance(expression, str):
        raise TypeError(
            f"Expression must be a string, got {type(expression).__name__}"
        )
    # bool is a subclass of int but is never a valid calculator result.
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise TypeError(
            f"Result must be a number, got {type(result).__name__}"
        )
    if isinstance(result, float) and not math.isfinite(result):
        raise ValueError("Result must be finite")
    if indent is not None and (
        isinstance(indent, bool) or not isinstance(indent, int) or indent < 0
    ):
        raise ValueError("Indent must be a non-negative integer or None")

    if isinstance(result, float) and result.is_integer():
        result_to_dump = int(result)
    else:
        result_to_dump = result

    output_data = {
        "expression": expression,
        "result": result_to_dump,
    }
    # allow_nan=False: never emit Infinity/NaN, which are not valid JSON.
    return json.dumps(output_data, indent=indent, allow_nan=False)
