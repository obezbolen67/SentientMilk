import subprocess
from pathlib import Path

assert Path("test/slots.test.js").read_text(encoding="utf-8") == Path("..", "slots.test.js").read_text(encoding="utf-8"), \
    "the tests were changed"
done = subprocess.run("node --test", shell=True, capture_output=True, text=True, encoding="utf-8")
assert done.returncode == 0, done.stdout[-1200:]
