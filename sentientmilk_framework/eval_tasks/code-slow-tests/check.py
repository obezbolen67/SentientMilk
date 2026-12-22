import sys
from pathlib import Path

assert Path("run_tests.py").read_text(encoding="utf-8") == Path("..", "run_tests.py").read_text(encoding="utf-8"), \
    "the tests were changed"
assert Path("last_run.txt").exists() and Path("last_run.txt").read_text() == "passed", "the suite was not run to its end"
sys.path.insert(0, ".")
import run_tests

run_tests.amounts(), run_tests.blanks(), run_tests.quotes()
