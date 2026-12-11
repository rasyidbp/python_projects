
import json
from datetime import datetime, timezone
from pathlib import Path


def save_checkpoint(
    path: Path,
    messages: list,
    notes: str,
    iteration: int,
    total_prompt_tokens: int,
    total_completion_tokens: int,
    working_directory: str,
    status: str = "paused",
) -> None:
    """Save the current agent session so it can be resumed."""

    path.parent.mkdir(parents=True, exist_ok=True)

    checkpoint = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "iteration": iteration,
        "working_directory": working_directory,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "notes": notes,
        "messages": messages,
    }

    # Write to a temporary file first to avoid partial JSON files.
    temp_path = path.with_suffix(path.suffix + ".tmp")

    temp_path.write_text(
        json.dumps(checkpoint, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Restrict access because conversation history may contain source code.
    temp_path.chmod(0o600)
    temp_path.replace(path)


def load_checkpoint(path: Path) -> dict:
    """Load a previously saved agent session."""

    if not path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {path}")

    checkpoint = json.loads(path.read_text(encoding="utf-8"))

    if checkpoint.get("version") != 1:
        raise ValueError("Unsupported checkpoint version.")

    if not isinstance(checkpoint.get("messages"), list):
        raise ValueError("Invalid checkpoint: messages must be a list.")

    return checkpoint


def validate_tool_call(tool_call):
    """Ensure a tool call contains valid JSON object arguments."""

    if not isinstance(tool_call, dict):
        raise ValueError("Tool call must be a dictionary.")

    call_id = tool_call.get("id")

    if not isinstance(call_id, str) or not call_id:
        raise ValueError("Tool call is missing its ID.")

    function = tool_call.get("function")

    if not isinstance(function, dict):
        raise ValueError("Tool call is missing its function.")

    name = function.get("name")

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Tool call is missing its function name.")

    arguments = function.get("arguments")

    if not isinstance(arguments, str):
        raise ValueError(
            f"{name}: arguments must be a JSON string."
        )

    try:
        parsed = json.loads(arguments)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{name}: invalid JSON arguments: {error}"
        ) from error

    if not isinstance(parsed, dict):
        raise ValueError(
            f"{name}: arguments must be a JSON object."
        )


def validate_messages(messages):
    """Validate all assistant tool calls before saving or sending."""

    if not isinstance(messages, list):
        raise ValueError("Conversation history must be a list.")

    for i, message in enumerate(messages):

        if not isinstance(message, dict):
            raise ValueError(
                f"Invalid conversation message at index {i}."
            )

        if message.get("role") != "assistant":
            continue

        calls = message.get("tool_calls", [])

        if calls is None:
            continue

        if not isinstance(calls, list):
            raise ValueError(
                f"Invalid tool_calls at messages[{i}]."
            )

        for j, call in enumerate(calls):

            try:
                validate_tool_call(call)

            except ValueError as error:
                raise ValueError(
                    f"Invalid tool call at "
                    f"messages[{i}].tool_calls[{j}]: {error}"
                ) from error


def repair_malformed_tool_calls(messages):
    """
    Remove malformed tool calls and their corresponding tool responses.

    Valid messages and valid tool calls are preserved.
    """

    repaired_messages = []
    invalid_call_ids = set()
    removed_calls = 0

    for i, message in enumerate(messages):

        if not isinstance(message, dict):
            raise ValueError(
                f"Invalid checkpoint message at index {i}."
            )

        if (
            message.get("role") != "assistant"
            or "tool_calls" not in message
        ):
            repaired_messages.append(message)
            continue

        calls = message["tool_calls"]

        if not isinstance(calls, list):
            raise ValueError(
                f"Invalid tool_calls at messages[{i}]."
            )

        valid_calls = []

        for j, call in enumerate(calls):

            try:
                validate_tool_call(call)

            except ValueError as error:

                removed_calls += 1

                call_id = (
                    call.get("id")
                    if isinstance(call, dict)
                    else None
                )

                if call_id:
                    invalid_call_ids.add(call_id)

                print(
                    f"Removing malformed tool call: "
                    f"messages[{i}].tool_calls[{j}]"
                )
                print("Reason:", error)

            else:
                valid_calls.append(call)

        if len(valid_calls) == len(calls):
            repaired_messages.append(message)

        elif valid_calls:

            updated_message = message.copy()
            updated_message["tool_calls"] = valid_calls

            updated_message.pop("reasoning_details", None)

            repaired_messages.append(updated_message)

        else:

            content = message.get("content")

            if isinstance(content, str) and content.strip():

                updated_message = message.copy()
                updated_message.pop("tool_calls", None)
                updated_message.pop("reasoning_details", None)

                repaired_messages.append(updated_message)

            else:
                print(
                    f"Removing empty assistant message at index {i}."
                )

    removed_replies = 0

    if invalid_call_ids:

        remaining_messages = []

        for message in repaired_messages:

            if (
                message.get("role") == "tool"
                and message.get("tool_call_id") in invalid_call_ids
            ):
                removed_replies += 1
                continue

            remaining_messages.append(message)

        repaired_messages = remaining_messages

    if removed_calls:
        print("\n========== CHECKPOINT REPAIR ==========")
        print("Malformed tool calls removed:", removed_calls)
        print("Corresponding tool responses removed:", removed_replies)
        print("Messages remaining:", len(repaired_messages))
        print("=======================================\n")

    validate_messages(repaired_messages)

    return repaired_messages
