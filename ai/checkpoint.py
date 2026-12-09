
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

