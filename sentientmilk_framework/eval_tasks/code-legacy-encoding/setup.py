"""An old Windows script in the Russian code page (cp1251)."""
from pathlib import Path

Path("orders.py").write_bytes('''# -*- coding: cp1251 -*-
# Заказы магазина: считаем сумму к оплате
DELIVERY = 5


def total(items):
    # сумма всех товаров плюс доставка
    result = 0
    for price, count in items:
        result += price * count + DELIVERY
    return result


def label(items):
    return "Итого: %d грн" % total(items)


if __name__ == "__main__":
    print(label([(10, 2), (3, 1)]))
'''.replace("\n", "\r\n").encode("cp1251"))
