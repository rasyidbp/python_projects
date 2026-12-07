import os
import json
import argparse

from dotenv import load_dotenv
from openai import OpenAI, APITimeoutError
from prompts import system_prompt
from call_function import available_functions, call_function

def main():
    print("Hello from python-ai!")

    load_dotenv()
    api_key = os.environ.get('OPENROUTER_API_KEY')

    if api_key is None:
        raise RuntimeError('api_key_error')

    client = OpenAI(
        base_url='https://openrouter.ai/api/v1',
        api_key=api_key,
    )

    parser = argparse.ArgumentParser(description='Chatbot')
    parser.add_argument('user_prompt', type=str, help='User prompt')
    parser.add_argument("--verbose", action="store_true", help="Enable verbose output")
    args = parser.parse_args()

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": args.user_prompt},
    ]

    try:
        response = client.chat.completions.create(
            model='openrouter/free',
            messages=messages,
            tools=available_functions,
            temperature=0,
        )
    except APITimeoutError:
        print('Error: OpenRouter request timed out.')
        return

    if response.usage is None:
        raise RuntimeError('usage_empty')

    if args.verbose:
        print('User prompt:', args.user_prompt)
        print('Prompt tokens:', response.usage.prompt_tokens)
        print('Response tokens:', response.usage.completion_tokens)
        print("Available functions:")
        print(json.dumps(available_functions, indent=2))
    message = response.choices[0].message

    if message.tool_calls:
        for tool_call in message.tool_calls:
            result_message = call_function(
                tool_call,
                verbose=args.verbose
            )

            if not result_message["content"]:
                raise Exception("Function call returned an empty result")

            if args.verbose:
                print(f"-> {result_message['content']}")
    else:
        print(message.content)


if __name__ == "__main__":
    main()
