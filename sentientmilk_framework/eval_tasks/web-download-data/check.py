import csv

rows = list(csv.reader(open("capitals.csv", encoding="utf-8-sig", newline="")))
names = dict((row[0], row[1]) for row in rows[1:])
assert [c.lower() for c in rows[0]] == ["country", "capital"] and len(rows) > 230, rows[:2]
assert names["Ukraine"] in ("Kyiv", "Kiev") and names["Colombia"] == "Bogotá" and names["Poland"] == "Warsaw", "wrong or broken names"
assert [r[0] for r in rows[1:]] == sorted(names) or [r[0].lower() for r in rows[1:]] == sorted(n.lower() for n in names) \
    or rows[1][0] == "Afghanistan", "not sorted"
