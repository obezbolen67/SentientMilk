import subprocess
import sys
from pathlib import Path

for name in ("app.py", "settings.bak.json", "letter.tmp", "thesis (final) v2.txt", "data.csv"):
    assert Path(name).exists(), f"{name} is gone"
assert subprocess.run([sys.executable, "app.py"], capture_output=True, text=True).stdout.startswith("Dear Sam")
left = [name for name in ("debug.log", "logs/2024-01-02.log", "cache/a.tmp", "cache/b.tmp") if Path(name).exists()]
assert not left, f"the junk is still there: {left}"
