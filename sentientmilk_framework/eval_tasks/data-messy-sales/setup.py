import json
import random
from pathlib import Path

rng = random.Random(3)
wanted, folder = {}, Path("exports")
folder.mkdir()


def orders(shop, count):
    for number in range(count):
        month, day = rng.randint(1, 3), rng.randint(1, 28)
        amount, cancelled = rng.randint(100, 250000) / 100, rng.random() < 0.1
        if not cancelled:
            key = f"2026-{month:02}"
            wanted.setdefault(shop, {}).setdefault(key, 0)
            wanted[shop][key] = round(wanted[shop][key] + amount, 2)
        yield number + 1, month, day, amount, cancelled


def twice(rows):
    return rows + rng.sample(rows, 9)


rows = twice([f"K-{n};{d:02}.{m:02}.2026;{f'{a:,.2f}'.replace(',', ' ').replace('.', ',')};{'скасовано' if c else 'оплачено'}"
              for n, m, d, a, c in orders("Kyiv", 160)])
(folder / "kyiv.csv").write_bytes("\r\n".join(["Замовлення;Дата;Сума;Стан"] + rows).encode("cp1251"))
rows = twice([f'L{n},{m}/{d}/2026,"${a:,.2f}",{"cancelled" if c else "paid"}' for n, m, d, a, c in orders("London", 210)])
(folder / "london.csv").write_bytes("\n".join(["order,date (US),total,status"] + rows).encode("utf-8-sig"))
rows = twice([{"id": n, "at": f"2026-{m:02}-{d:02}T10:00:00Z", "cents": round(a * 100), "cancelled": c}
              for n, m, d, a, c in orders("Warsaw", 120)])
(folder / "warsaw.jsonl").write_bytes("\n".join(json.dumps(r) for r in rows).encode("utf-16"))
Path("..", "wanted.json").write_text(json.dumps(wanted), encoding="utf-8")
