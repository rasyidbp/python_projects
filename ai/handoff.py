from pathlib import Path


def generate_handoff_notes(client, messages, iteration, model):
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
            model=model,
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
