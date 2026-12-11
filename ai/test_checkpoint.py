import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from checkpoint import (
    load_checkpoint,
    repair_malformed_tool_calls,
    save_checkpoint,
    validate_messages,
    validate_tool_call,
)


def make_tool_call(call_id="call-good", arguments='{"directory": "."}'):
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": "get_files_info",
            "arguments": arguments,
        },
    }


class TestToolCallValidation(unittest.TestCase):
    def test_accepts_valid_tool_call(self):
        self.assertIsNone(validate_tool_call(make_tool_call()))

    def test_rejects_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            validate_tool_call(make_tool_call(arguments="{invalid"))

    def test_rejects_non_object_arguments(self):
        with self.assertRaisesRegex(ValueError, "JSON object"):
            validate_tool_call(make_tool_call(arguments="[]"))

    def test_rejects_missing_call_id(self):
        call = make_tool_call()
        call.pop("id")
        with self.assertRaisesRegex(ValueError, "missing its ID"):
            validate_tool_call(call)

    def test_validates_assistant_messages(self):
        validate_messages([
            {"role": "assistant", "tool_calls": [make_tool_call()]}
        ])

    def test_rejects_malformed_assistant_messages(self):
        with self.assertRaisesRegex(ValueError, "Invalid tool call"):
            validate_messages([
                {
                    "role": "assistant",
                    "tool_calls": [make_tool_call(arguments="{invalid")],
                }
            ])


class TestRepairMalformedToolCalls(unittest.TestCase):
    def test_removes_malformed_call_and_matching_tool_reply(self):
        messages = [
            {"role": "user", "content": "Do the task."},
            {
                "role": "assistant",
                "tool_calls": [make_tool_call("call-bad", "{invalid")],
            },
            {
                "role": "tool",
                "tool_call_id": "call-bad",
                "content": "Stale tool response",
            },
            {"role": "assistant", "content": "Previous valid answer."},
        ]

        with redirect_stdout(io.StringIO()):
            repaired = repair_malformed_tool_calls(messages)

        self.assertEqual(repaired, [messages[0], messages[3]])

    def test_preserves_valid_sibling_calls(self):
        valid_call = make_tool_call("call-good")
        invalid_call = make_tool_call("call-bad", "{invalid")
        messages = [
            {
                "role": "assistant",
                "tool_calls": [valid_call, invalid_call],
                "reasoning_details": {"private": "provider metadata"},
            },
            {
                "role": "tool",
                "tool_call_id": "call-good",
                "content": "Valid result",
            },
            {
                "role": "tool",
                "tool_call_id": "call-bad",
                "content": "Stale result",
            },
        ]

        with redirect_stdout(io.StringIO()):
            repaired = repair_malformed_tool_calls(messages)

        self.assertEqual(repaired[0]["tool_calls"], [valid_call])
        self.assertNotIn("reasoning_details", repaired[0])
        self.assertEqual(
            [message.get("tool_call_id") for message in repaired[1:]],
            ["call-good"],
        )


class TestCheckpointPersistence(unittest.TestCase):
    def test_save_and_load_round_trip(self):
        messages = [{"role": "user", "content": "Continue the task."}]

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sessions" / "session.json"

            save_checkpoint(
                path=path,
                messages=messages,
                notes="Resume from the latest state.",
                iteration=3,
                total_prompt_tokens=120,
                total_completion_tokens=45,
                working_directory="/tmp/workspace",
                status="paused",
            )

            checkpoint = load_checkpoint(path)

        self.assertEqual(checkpoint["messages"], messages)
        self.assertEqual(checkpoint["notes"], "Resume from the latest state.")
        self.assertEqual(checkpoint["iteration"], 3)
        self.assertEqual(checkpoint["status"], "paused")


if __name__ == "__main__":
    unittest.main()
