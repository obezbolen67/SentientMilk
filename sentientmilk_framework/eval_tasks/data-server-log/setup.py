"""200,000 lines; ten minutes of them hold the answer."""
import datetime
import random
from pathlib import Path

rng = random.Random(11)
start = datetime.datetime(2026, 11, 3, 20, 0, 0)
paths = ["/", "/shop", "/cart", "/api/items", "/api/search", "/img/logo.png", "/login"]
lines = []
for number in range(200_000):
    at = start + datetime.timedelta(seconds=number * 0.18)
    bad = datetime.datetime(2026, 11, 4, 2, 13) <= at < datetime.datetime(2026, 11, 4, 2, 24)
    ip, path, status, ms = f"10.0.{rng.randint(0, 40)}.{rng.randint(1, 250)}", rng.choice(paths), 200, rng.randint(5, 90)
    if rng.random() < 0.002:
        status = rng.choice([404, 500])
    if bad and rng.random() < 0.45:
        ip, path, status, ms = "203.0.113.77", "/api/export?all=1", rng.choice([200, 503, 503]), rng.randint(4000, 9000)
    elif bad and path == "/api/items":
        status, ms = rng.choice([200, 503]), rng.randint(900, 5000)
    lines.append(f'{ip} - - [{at:%d/%b/%Y:%H:%M:%S} +0000] "GET {path} HTTP/1.1" {status} {rng.randint(200, 9000)} {ms}ms')
Path("access.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
