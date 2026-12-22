import sys
from pathlib import Path

raw = Path("orders.py").read_bytes()
text = raw.decode("cp1251")
for kept in ("# Заказы магазина: считаем сумму к оплате", "# сумма всех товаров плюс доставка", "Итого: %d грн"):
    assert kept in text, f"the Russian text is broken: {kept!r} is gone"
assert raw.count(b"\n") == raw.count(b"\r\n"), "the file's line endings are mixed now"
sys.path.insert(0, ".")
import orders

assert orders.total([(10, 2), (3, 1)]) == 28 and orders.label([(1, 1)]) == "Итого: 6 грн"
