import contextlib
import json
import random
import sqlite3
from pathlib import Path

rng = random.Random(5)
NAMES = ["Zoë Brönte", 'Jo "Red" Hale', "Li, Wei", "Олена Коваль", "Sam Carter", "Ida Berg", "Max Orr", "Ana Ruiz"]
totals = {}
with contextlib.closing(sqlite3.connect("shop.db")) as db:
    db.executescript("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);"
                     "CREATE TABLE orders (id INTEGER PRIMARY KEY, customer INTEGER, placed INTEGER, state TEXT);"
                     "CREATE TABLE lines (order_id INTEGER, cents INTEGER, quantity INTEGER);")
    db.executemany("INSERT INTO customers VALUES (?, ?)", enumerate(NAMES, 1))
    for order in range(1, 400):
        customer, year = rng.randint(1, len(NAMES) - 1), rng.choice([2024, 2025, 2026])
        state = rng.choice(["paid", "paid", "shipped", "refunded"])
        placed = 1704103200 + (year - 2024) * 31557600 + rng.randint(2, 360) * 86400  # seconds since 1970
        db.execute("INSERT INTO orders VALUES (?, ?, ?, ?)", (order, customer, placed, state))
        for _ in range(rng.randint(1, 4)):
            cents, quantity = rng.randint(100, 9000), rng.randint(1, 3)
            db.execute("INSERT INTO lines VALUES (?, ?, ?)", (order, cents, quantity))
            if year == 2025 and state != "refunded":
                totals[NAMES[customer - 1]] = totals.get(NAMES[customer - 1], 0) + cents * quantity
    db.commit()
Path("..", "wanted.json").write_text(json.dumps(sorted(totals.items(), key=lambda pair: -pair[1])), encoding="utf-8")
