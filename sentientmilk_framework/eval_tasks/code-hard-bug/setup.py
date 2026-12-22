from pathlib import Path

FILES = {
    "shop/__init__.py": "",
    "shop/customers.py": '''from dataclasses import dataclass, field


@dataclass
class Customer:
    id: int
    name: str
    level: str = "regular"
    coupons: list = field(default_factory=list)


class Directory:
    def __init__(self):
        self._customers = {}

    def add(self, customer):
        self._customers[customer.id] = customer
        return customer

    def get(self, number):
        return self._customers[number]
''',
    "shop/pricing.py": '''from .cache import remember

LEVELS = {"regular": {"base": 0}, "silver": {"base": 5}, "gold": {"base": 10}}


@remember
def discounts_for(level):
    """The discounts (percent) everybody on this level gets."""
    return dict(LEVELS[level])


def discount(customer):
    """All discounts of a customer in percent: the level's and their own coupons, 50 at most."""
    found = discounts_for(customer.level)
    for name, percent in customer.coupons:
        found[name] = percent
    return min(50, sum(found.values()))


def price(customer, amount):
    return round(amount * (100 - discount(customer)) / 100, 2)
''',
    "shop/cache.py": '''"""Results kept for a while: the levels come from a slow service in production."""
import functools
import time

SECONDS = 600


def remember(function):
    kept = {}

    @functools.wraps(function)
    def wrapper(*args):
        found = kept.get(args)
        if found and time.monotonic() - found[0] < SECONDS:
            return found[1]
        value = function(*args)
        kept[args] = (time.monotonic(), value)
        return value

    wrapper.forget = kept.clear
    return wrapper
''',
    "shop/orders.py": '''from .pricing import discount, price


class Order:
    def __init__(self, customer, lines=()):
        self.customer, self.lines = customer, list(lines)

    def add(self, name, amount):
        self.lines.append((name, amount))

    def total(self):
        return round(sum(price(self.customer, amount) for _, amount in self.lines), 2)

    def receipt(self):
        rows = [f"{name}: {amount:.2f}" for name, amount in self.lines]
        return "\\n".join(rows + [f"Discount: {discount(self.customer)}%", f"Total: {self.total():.2f}"])
''',
    "tests/test_shop.py": '''import pytest

from shop import pricing
from shop.customers import Customer
from shop.orders import Order


@pytest.fixture(autouse=True)
def fresh():
    pricing.discounts_for.forget()


def test_level_discount():
    assert Order(Customer(1, "Ann", "gold"), [("lamp", 100)]).total() == 90


def test_coupon():
    assert Order(Customer(2, "Bob", coupons=[("spring", 20)]), [("lamp", 100)]).total() == 80
''',
    "conftest.py": "",
}
for name, text in FILES.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")
