import os
import subprocess
import sys
import tempfile
from pathlib import Path

env = {**os.environ, "TODO_FILE": str(Path(tempfile.mkdtemp()) / "todo.json")}


def todo(*args):
    done = subprocess.run([sys.executable, "-m", "todo", *args], capture_output=True, text=True, env=env)
    return done.returncode, done.stdout + done.stderr


def items():
    return todo("list")[1].splitlines()


assert todo("undo") == (1, "Nothing to undo.\n"), todo("undo")
todo("add", "a"), todo("add", "b"), todo("done", "1")
todo("list"), todo("done", "9")  # neither changes anything: undo must not count them
assert items() == ["1. [x] a", "2. [ ] b"], items()
todo("clear")
todo("remove", "2")
assert items() == []
for wanted in (["2. [ ] b"], ["1. [x] a", "2. [ ] b"], ["1. [ ] a", "2. [ ] b"], ["1. [ ] a"], []):
    code, said = todo("undo")
    assert code == 0 and items() == wanted, (said, items(), wanted)
assert todo("undo")[0] == 1
assert "undo" in Path("README.md").read_text(encoding="utf-8").lower(), "the README does not mention it"
assert any("undo" in p.read_text(encoding="utf-8") for p in Path("tests").glob("*.py")), "no tests for it"
tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True, text=True)
assert tests.returncode == 0, tests.stdout[-1200:]
