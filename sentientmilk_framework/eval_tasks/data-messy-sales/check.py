import json
import sys
from pathlib import Path

wanted = json.loads(Path("..", "wanted.json").read_text(encoding="utf-8"))
found = json.loads(Path("summary.json").read_text(encoding="utf-8-sig"))
found = {shop.title(): {month: round(value, 2) for month, value in months.items()} for shop, months in found.items()}
assert found == wanted, f"{found}\nwanted {wanted}"
best = max(wanted, key=lambda shop: sum(wanted[shop].values()))
said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert best in said, f"the reply does not name {best}"
