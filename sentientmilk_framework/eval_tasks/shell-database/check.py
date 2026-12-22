import csv
import json
import sys
from pathlib import Path

wanted = json.loads(Path("..", "wanted.json").read_text(encoding="utf-8"))
with open("top.csv", encoding="utf-8-sig", newline="") as file:
    rows = list(csv.reader(file))
assert rows[0] == ["name", "total"], rows[0]
found = [[name, round(float(total) * 100)] for name, total in rows[1:]]
assert found in (wanted, [[n, c * 100] for n, c in wanted]), f"{found}\nwanted {wanted}"
said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert all(name in said for name, _ in wanted[:3]), "the reply does not name the three"
