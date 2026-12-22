import csv
import json
import sys

OAT, SOY = [42, 55, 61, 38, 70, 90], [30, 25, 47, 52, 33, 71]
rows = list(csv.reader(open("chart.csv", encoding="utf-8-sig")))[1:]
found = [(float(row[1]), float(row[2])) for row in rows]
assert len(found) == 6 and all(abs(a - x) <= 2 and abs(b - y) <= 2 for (a, b), x, y in zip(found, OAT, SOY)), found
said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert "May" in said, "the biggest gap is in May"
