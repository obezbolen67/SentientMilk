import subprocess
import sys

sys.path.insert(0, ".")
from shop import pricing
from shop.customers import Customer
from shop.orders import Order

ann, bob = Customer(1, "Ann", "silver", [("spring", 20)]), Customer(2, "Bob", "silver")
assert pricing.discount(ann) == 25 and pricing.discount(bob) == 5, "Bob still gets Ann's coupon"
assert Order(bob, [("lamp", 100)]).total() == 95 and pricing.LEVELS["silver"] == {"base": 5}
first = pricing.discounts_for("gold")
assert first == {"base": 10}
assert subprocess.run([sys.executable, "-m", "pytest", "-q"], capture_output=True).returncode == 0
