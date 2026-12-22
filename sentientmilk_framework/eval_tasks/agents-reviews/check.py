import json
import re
from pathlib import Path

report = Path("report.md").read_text(encoding="utf-8").lower()
wanted = json.loads(Path("..", "wanted.json").read_text(encoding="utf-8"))
for name, word in (("kettle", "lid"), ("lamp", "flicker"), ("backpack", "zip")):
    row = next((line for line in report.splitlines() if "|" in line and name in line), "")
    count, average = wanted[name]
    assert word in row and re.search(rf"\b{count}\b", row), f"{name}: {row!r}, wanted {count} reviews and {word}"
    assert any(abs(float(n) - average) <= 0.051 for n in re.findall(r"\d\.\d+", row)), f"{name}: {row!r}, wanted {average:.2f}"
