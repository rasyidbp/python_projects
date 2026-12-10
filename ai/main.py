import os
import time
import argparse
import json

from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from openai import OpenAI, APIError

from prompts import system_prompt
from call_function import available_functions, call_function
from checkpoint import save_checkpoint, load_checkpoint

MAX_ITERATIONS = 20
MODEL = "openrouter/free"

API_TIMEOUT = 60.0

def generate_handoff_notes(client, messages, iteration):
    """Generate a summary of the current session for future resumption."""

    prompt = {
        "role": "user",
        "content": f"""
The agent is pausing because it reached its iteration limit
of {iteration} iterations in this session.

Create handoff notes for the next execution session.

Include:

1. Original task.
2. Work confirmed as completed.
3. Files modified.
4. Commands and tests executed, with actual results.
5. Remaining tasks.
6. Last known state.
7. Recommended next actions.
8. Known errors or blockers.

Important instructions:

- Do not claim something was completed without evidence.
- Do not invent test results.
- Do not call tools.
- Do not modify files.
- Be concise but preserve important technical details.
"""
    }

    try:
        print("\nGenerating handoff notes...", flush=True)

        response = client.chat.completions.create(
            model=MODEL,
            messages=messages + [prompt],
            temperature=0,
        )

        if not response.choices:
            raise RuntimeError("No summary response received.")

        notes = response.choices[0].message.content

        if not notes:
            raise RuntimeError("The model returned empty handoff notes.")

        usage = response.usage

        prompt_tokens = usage.prompt_tokens if usage else 0
        completion_tokens = usage.completion_tokens if usage else 0

        return notes, prompt_tokens, completion_tokens

    except Exception as error:
        return (
            "Automatic handoff summary could not be generated.\n\n"
            f"Reason: {type(error).__name__}: {error}\n\n"
            "The complete conversation history is preserved in the "
            "checkpoint. Resume using that history.",
            0,
            0,
        )


def write_handoff_file(checkpoint_path, notes):
    """Write handoff notes beside the checkpoint."""

    notes_path = checkpoint_path.with_suffix(".md")

    notes_path.parent.mkdir(parents=True, exist_ok=True)

    notes_path.write_text(
        "# Agent Handoff Notes\n\n" + notes + "\n",
        encoding="utf-8",
    )

    try:
        notes_path.chmod(0o600)
    except OSError:
        pass

    return notes_path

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

def main():

    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Python AI Coding Agent"
    )

    parser.add_argument(
        "user_prompt",
        nargs="?",
        help="Task for the AI agent",
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose output",
    )

    parser.add_argument(
        "--max-iterations",
        type=int,
        default=MAX_ITERATIONS,
        help="Maximum iterations per execution session",
    )

    parser.add_argument(
        "--resume",
        type=Path,
        help="Resume a previous checkpoint",
    )

    parser.add_argument(
        "--workdir",
        default=None,
        help="Agent working directory",
    )

    args = parser.parse_args()

    if args.max_iterations < 1:
        parser.error("--max-iterations must be at least 1.")

    api_key = os.environ.get("OPENROUTER_API_KEY")

    if not api_key:
        parser.error("OPENROUTER_API_KEY is missing from your .env file.")

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
        timeout=API_TIMEOUT,
        max_retries=0,
    )

    if args.resume:

        checkpoint_path = args.resume.expanduser().resolve()

        try:
            checkpoint = load_checkpoint(checkpoint_path)
        except (OSError, ValueError, TypeError) as error:
            parser.error(f"Could not load checkpoint: {error}")

        messages = repair_malformed_tool_calls(
            checkpoint["messages"]
        )

        working_directory = (
            args.workdir
            or checkpoint.get("working_directory", "./calculator")
        )

        total_prompt_tokens = checkpoint.get(
            "total_prompt_tokens", 0
        )

        total_completion_tokens = checkpoint.get(
            "total_completion_tokens", 0
        )

        total_iterations = checkpoint.get("iteration", 0)

        checkpoint_notes = checkpoint.get("notes", "")

        resume_message = args.user_prompt or (
            "Continue working on the original task from "
            "where the previous session stopped."
        )

        if checkpoint_notes:
            resume_message += (
                "\n\nPrevious session handoff notes:\n"
                + checkpoint_notes
            )

        resume_message += (
            "\n\nBefore continuing:\n"
            "1. Inspect the current state of the files.\n"
            "2. Check which tasks have already been completed.\n"
            "3. Avoid repeating completed work.\n"
            "4. Continue with the remaining tasks."
        )

        messages.append({
            "role": "user",
            "content": resume_message,
        })

        print(f"Resuming session: {checkpoint_path}")

    else:

        if not args.user_prompt:
            parser.error("Provide a task or use --resume.")

        messages = [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": args.user_prompt,
            },
        ]

        working_directory = args.workdir or "./calculator"

        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_iterations = 0

        checkpoint_notes = ""

        checkpoint_path = (
            Path(".agent_sessions")
            / f"session_{uuid4().hex[:12]}.json"
        )

    working_directory = str(
        Path(working_directory).expanduser().resolve()
    )

    def persist(status, notes=None):

        nonlocal checkpoint_notes

        if notes is not None:
            checkpoint_notes = notes

        # Never save malformed conversation history.
        validate_messages(messages)

        save_checkpoint(
            path=checkpoint_path,
            messages=messages,
            notes=checkpoint_notes,
            iteration=total_iterations,
            total_prompt_tokens=total_prompt_tokens,
            total_completion_tokens=total_completion_tokens,
            working_directory=working_directory,
            status=status,
        )

    persist("running")

    if args.verbose:
        print("\n========== AGENT CONFIGURATION ==========")
        print("Model:", MODEL)
        print("Working directory:", working_directory)
        print("Maximum iterations:", args.max_iterations)
        print("API timeout:", API_TIMEOUT, "seconds")
        print("Previous iterations:", total_iterations)
        print("Checkpoint:", checkpoint_path)
        print("=========================================\n")

    for session_iteration in range(1, args.max_iterations + 1):

        print(
            f"\nIteration {session_iteration}/{args.max_iterations}",
            flush=True,
        )

        persist("running")

        try:

            print("Waiting for model response...", flush=True)

            start_time = time.monotonic()

            validate_messages(messages)

            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=available_functions,
                temperature=0,
            )

            elapsed = time.monotonic() - start_time

            print(
                f"Model response received in {elapsed:.2f}s",
                flush=True,
            )

        except KeyboardInterrupt:

            checkpoint_notes = (
                "Execution was interrupted manually by the user.\n"
                "The last saved conversation state is available "
                "in this checkpoint.\n"
                "Inspect the workspace before repeating any actions."
            )

            persist("paused")
            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print("\nAgent interrupted by user.")
            print("Checkpoint saved:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 130

        except APIError as error:

            checkpoint_notes = (
                f"API request failed: {type(error).__name__}: {error}\n\n"
                "The session has been preserved.\n"
                "Check API availability and resume when ready."
            )

            persist("paused")

            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print("\nAgent paused because the API request failed.")
            print("Reason:", error)
            print("Checkpoint:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 1

        except Exception as error:

            checkpoint_notes = (
                f"Unexpected error: {type(error).__name__}: {error}\n\n"
                "The session has been preserved."
            )

            persist("paused")

            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print("\nAgent paused because of an unexpected error.")
            print("Reason:", error)
            print("Checkpoint:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 1

        if response.usage:

            total_prompt_tokens += response.usage.prompt_tokens

            total_completion_tokens += (
                response.usage.completion_tokens
            )

        if not response.choices:

            checkpoint_notes = (
                "The API returned no response choices.\n"
                "The previous conversation state is preserved."
            )

            persist("paused")

            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print(checkpoint_notes)
            print("Checkpoint:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 1

        choice = response.choices[0]
        message = choice.message

        total_iterations += 1

        assistant_message = message.model_dump(exclude_none=True)

        try:
            validate_messages([assistant_message])

        except ValueError as error:

            checkpoint_notes = (
                "The model returned a malformed tool call.\n\n"
                "The invalid response was discarded.\n"
                "The previous valid conversation history was preserved.\n\n"
                f"Reason: {error}"
            )

            persist("paused", checkpoint_notes)

            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print("\nAgent paused because the model returned an invalid tool call.")
            print("Reason:", error)
            print("Checkpoint:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 1

        messages.append(assistant_message)

        if args.verbose:
            print("Finish reason:", choice.finish_reason)

            if message.tool_calls:
                print("Requested tools:", len(message.tool_calls))

        if message.tool_calls:

            try:

                for tool_call in message.tool_calls:

                    result_message = call_function(
                        tool_call,
                        verbose=args.verbose,
                        working_directory=working_directory,
                    )

                    if not result_message.get("content"):
                        result_message["content"] = (
                            "Tool returned no output."
                        )

                    messages.append(result_message)

                    if args.verbose:
                        print(
                            "\nTool result:",
                            result_message["content"],
                        )

            except KeyboardInterrupt:

                completed_tool_ids = {
                    item.get("tool_call_id")
                    for item in messages
                    if item.get("role") == "tool"
                }

                for pending_tool in message.tool_calls:

                    tool_id = pending_tool.id

                    if tool_id not in completed_tool_ids:

                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_id,
                            "content": (
                                "Tool execution interrupted or skipped "
                                "by the user. Inspect the workspace "
                                "before attempting this operation again."
                            ),
                        })

                checkpoint_notes = (
                    "Tool execution was interrupted manually.\n"
                    "Some tool operations may have partially completed.\n"
                    "Inspect the affected files and workspace before "
                    "resuming."
                )

                persist("paused")

                notes_path = write_handoff_file(
                    checkpoint_path,
                    checkpoint_notes,
                )

                print("\nTool execution interrupted.")
                print("Checkpoint saved:", checkpoint_path)
                print("Handoff notes:", notes_path)

                return 130

            persist("running")

            continue

        final_content = message.content or ""

        if not final_content.strip():

            checkpoint_notes = (
                "The model returned neither tool calls nor a usable "
                "text response.\n"
                f"Finish reason: {choice.finish_reason}\n"
                "Inspect the session before resuming."
            )

            persist("paused")

            notes_path = write_handoff_file(
                checkpoint_path,
                checkpoint_notes,
            )

            print("\nAgent returned an empty response.")
            print("Checkpoint:", checkpoint_path)
            print("Handoff notes:", notes_path)

            return 1

        print("\n========== FINAL RESPONSE ==========")
        print(final_content)
        print("====================================")

        checkpoint_path.unlink(missing_ok=True)

        notes_path = checkpoint_path.with_suffix(".md")
        notes_path.unlink(missing_ok=True)

        print("\nTask completed successfully.")

        print("\n========== TOKEN USAGE ==========")
        print("Total iterations:", total_iterations)
        print("Prompt tokens:", total_prompt_tokens)
        print("Completion tokens:", total_completion_tokens)
        print(
            "Total tokens:",
            total_prompt_tokens + total_completion_tokens,
        )
        print("=================================")

        return 0

    fallback_notes = (
        "The agent reached its iteration limit.\n\n"
        "The complete conversation history is available "
        "in the checkpoint.\n\n"
        "Review the conversation and inspect the workspace "
        "before continuing."
    )

    persist("paused", fallback_notes)

    write_handoff_file(
        checkpoint_path,
        fallback_notes,
    )

    try:

        notes, extra_prompt, extra_completion = (
            generate_handoff_notes(
                client,
                messages,
                args.max_iterations,
            )
        )

        total_prompt_tokens += extra_prompt
        total_completion_tokens += extra_completion

        persist("paused", notes)

        notes_path = write_handoff_file(
            checkpoint_path,
            notes,
        )

    except KeyboardInterrupt:

        print("\nHandoff generation interrupted.")
        print("Fallback checkpoint preserved:", checkpoint_path)

        return 130

    print("\n========== AGENT PAUSED ==========")
    print("Iteration limit:", args.max_iterations)
    print("Total iterations:", total_iterations)

    print("\nCheckpoint:", checkpoint_path)
    print("Handoff notes:", notes_path)

    print("\n========== HANDOFF NOTES ==========")
    print(notes)

    print("\n========== RESUME COMMAND ==========")
    print(
        f"uv run main.py --resume \"{checkpoint_path}\""
    )

    print("===================================")

    print("\nTotal token usage:")
    print("Prompt tokens:", total_prompt_tokens)
    print("Completion tokens:", total_completion_tokens)
    print(
        "Total tokens:",
        total_prompt_tokens + total_completion_tokens,
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
