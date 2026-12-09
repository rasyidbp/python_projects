import json
from collections.abc import Callable

from functions.get_files_info import get_files_info, schema_get_files_info
from functions.get_file_content import get_file_content, schema_get_file_content
from functions.run_python_file import run_python_file, schema_run_python_file
from functions.write_file import write_file, schema_write_file


available_functions = [
    schema_get_files_info,
    schema_get_file_content,
    schema_write_file,
    schema_run_python_file,
]

function_map: dict[str, Callable[..., str]] = {
    "get_files_info": get_files_info,
    "get_file_content": get_file_content,
    "run_python_file": run_python_file,
    "write_file": write_file,
}


def call_function(
    tool_call,
    verbose: bool = False,
    working_directory: str = "./calculator",
) -> dict:

    function_name = tool_call.function.name
    tool_call_id = tool_call.id

    try:
        function_args = json.loads(
            tool_call.function.arguments or "{}"
        )

        if not isinstance(function_args, dict):
            raise ValueError("Tool arguments must be a JSON object.")

        if function_name not in function_map:
            raise ValueError(f"Unknown function: {function_name}")

        # Always use the configured working directory.
        function_args["working_directory"] = working_directory

        if verbose:
            print(
                f" - Calling function: "
                f"{function_name}({function_args})"
            )

        result = function_map[function_name](**function_args)

        content = str(result) if result is not None else "Tool returned no result."

    except Exception as error:
        content = (
            f"Tool error: {type(error).__name__}: {error}"
        )

        if verbose:
            print(content)

    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": content,
    }
