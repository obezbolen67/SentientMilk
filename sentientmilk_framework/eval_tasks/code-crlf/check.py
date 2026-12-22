import sys
from pathlib import Path

sys.path.insert(0, ".")
import billing

raw = Path("billing.py").read_bytes()
assert raw.count(b"\n") == raw.count(b"\r\n"), "the file's line endings are mixed now"
assert billing.late_fee(100, 14) == 0 and billing.late_fee(10, 15) == 3.0 and billing.late_fee(1000, 30) == 50
lines = billing.summary("Ann", 10, 15).split("\n")
assert len(lines) == 4 and "3.00" in lines[2] and lines[3] == "Total: 13.00", lines
