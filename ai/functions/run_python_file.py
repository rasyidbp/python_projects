
import os
import subprocess


def run_python_file(
    working_directory: str,
    file_path: str,
    args: list[str] | None = None
) -> str:

    try:
        # Resolve absolute paths and symbolic links
        working_dir_abs = os.path.realpath(
            os.path.abspath(working_directory)
        )

        absolute_file_path = os.path.realpath(
            os.path.abspath(os.path.join(working_dir_abs, file_path))
        )

        # Check whether the file is inside the permitted directory
        valid_target_file = (
            os.path.commonpath([working_dir_abs, absolute_file_path])
            == working_dir_abs
        )

        if not valid_target_file:
            return (
                f'Error: Cannot execute "{file_path}" '
                "as it is outside the permitted working directory"
            )

        # Check whether the file exists and is a regular file
        if not os.path.isfile(absolute_file_path):
            return f'Error: "{file_path}" does not exist or is not a regular file'

        # Check Python file extension
        if not file_path.endswith(".py"):
            return f'Error: "{file_path}" is not a Python file'

        # Build the execution command
        command = ["python", absolute_file_path]

        # Append additional arguments
        if args:
            command.extend(args)

        # Execute the Python file
        result = subprocess.run(
            command,
            cwd=working_dir_abs,
            capture_output=True,
            text=True,
            timeout=30
        )

        # Build the output
        output = []

        if result.returncode != 0:
            output.append(f"Process exited with code {result.returncode}")

        if result.stdout:
            output.append(f"STDOUT: {result.stdout}")

        if result.stderr:
            output.append(f"STDERR: {result.stderr}")

        if not result.stdout and not result.stderr:
            output.append("No output produced")

        return "\n".join(output)

    except Exception as e:
        return f"Error: executing Python file: {e}"

schema_run_python_file = {
    "type": "function",
    "function": {
        "name": "run_python_file",
        "description": "Execute a Python file with optional command-line arguments.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "The path to the Python file to execute."
                },
                "args": {
                    "type": "array",
                    "items": {
                        "type": "string"
                    },
                    "description": "Optional command-line arguments to pass to the Python script."
                }
            },
            "required": ["file_path"]
        }
    }
}
