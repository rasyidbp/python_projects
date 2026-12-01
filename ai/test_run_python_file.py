
from functions.run_python_file import run_python_file


print("Test 1: Running main.py without arguments")
print(run_python_file("calculator", "main.py"))

print("\nTest 2: Running main.py with arguments")
print(run_python_file("calculator", "main.py", ["3 + 5"]))

print("\nTest 3: Running calculator tests")
print(run_python_file("calculator", "tests.py"))

print("\nTest 4: Attempting to execute outside working directory")
print(run_python_file("calculator", "../main.py"))

print("\nTest 5: Attempting to execute nonexistent file")
print(run_python_file("calculator", "nonexistent.py"))

print("\nTest 6: Attempting to execute a non-Python file")
print(run_python_file("calculator", "lorem.txt"))

