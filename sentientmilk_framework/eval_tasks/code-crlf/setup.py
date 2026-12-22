"""A module with Windows line endings, as most files of a Windows user have."""
from pathlib import Path

Path("billing.py").write_bytes('''"""Invoices of the workshop."""

RATE = 0.02


def late_fee(amount, days_late):
    """What a late invoice costs on top."""
    if days_late <= 0:
        return 0.0
    fee = amount * RATE * days_late
    return round(fee, 2)


def total(amount, days_late):
    return round(amount + late_fee(amount, days_late), 2)


def summary(name, amount, days_late):
    lines = [
        f"Invoice for {name}",
        f"Amount: {amount:.2f}",
        f"Total: {total(amount, days_late):.2f}",
    ]
    return "\\n".join(lines)
'''.replace("\n", "\r\n").encode())
