
import os
import json
import argparse

from dotenv import load_dotenv
from openai import OpenAI, APITimeoutError
from prompts import system_prompt
from call_function import available_functions, call_function


MAX_ITERATIONS = 20


def main():
    print("Hello from python-ai!")

    load_dotenv()
    api_key = os.environ.get("OPENROUTER_API_KEY")

    if api_key is None:
        raise RuntimeError("api_key_error")

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )

    parser = argparse.ArgumentParser(description="Chatbot")
    parser.add_argument("user_prompt", type=str, help="User prompt")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose output")
    args = parser.parse_args()

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": args.user_prompt},
    ]

    total_prompt_tokens = 0
    total_completion_tokens = 0

    if args.verbose:
        print("User prompt:", args.user_prompt)
        print("Available functions:")
        print(json.dumps(available_functions, indent=2))

    # Agent feedback loop
    for iteration in range(1, MAX_ITERATIONS + 1):

        try:
            response = client.chat.completions.create(
                model="openrouter/free",
                messages=messages,
                tools=available_functions,
                temperature=0,
            )
        except APITimeoutError:
            print("Error: OpenRouter request timed out.")
            return

        if response.usage is None:
            raise RuntimeError("usage_empty")

        total_prompt_tokens += response.usage.prompt_tokens
        total_completion_tokens += response.usage.completion_tokens

        if args.verbose:
            print(f"\nIteration: {iteration}/{MAX_ITERATIONS}")
            print("Prompt tokens:", response.usage.prompt_tokens)
            print("Response tokens:", response.usage.completion_tokens)

        message = response.choices[0].message

        # Preserve the assistant's response in conversation history.
        # Convert the SDK response object into a dictionary.
        messages.append(message.model_dump(exclude_none=True))

        # Check whether the assistant requested tool calls.
        if message.tool_calls:

            for tool_call in message.tool_calls:
                result_message = call_function(
                    tool_call,
                    verbose=args.verbose
                )

                if not result_message["content"]:
                    raise Exception("Function call returned an empty result")

                # Append the tool result to conversation history.
                messages.append(result_message)

                if args.verbose:
                    print(f"-> {result_message['content']}")

            # Continue the loop so the LLM can process the tool results.
            continue

        # No tool calls means the assistant has finished.
        print("\nFinal response:")
        print(message.content)

        break

    else:
        # The loop completed without receiving a final response.
        print(
            f"Error: Agent reached the maximum of "
            f"{MAX_ITERATIONS} iterations without a final response."
        )
        raise SystemExit(1)

    if args.verbose:
        print("\nTotal token usage:")
        print("Prompt tokens:", total_prompt_tokens)
        print("Response tokens:", total_completion_tokens)
        print("Total tokens:", total_prompt_tokens + total_completion_tokens)


if __name__ == "__main__":
    main()
