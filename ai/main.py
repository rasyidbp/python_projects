import os
import time
import argparse

from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from openai import OpenAI, APIError

from prompts import system_prompt
from call_function import available_functions, call_function
from checkpoint import (
    load_checkpoint,
    repair_malformed_tool_calls,
    save_checkpoint,
    validate_messages,
)
from handoff import generate_handoff_notes, write_handoff_file

MAX_ITERATIONS = 20
MODEL = "openrouter/free"

API_TIMEOUT = 60.0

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
                model=MODEL,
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
