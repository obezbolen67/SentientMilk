import json
import re
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8"))).lower()
assert re.search(r"\b72\b|three days|\b3 days", said), "wrong lifetime"
assert "plans.toml" in said and "lifetime.py" in said, "does not name where it is decided and what sets it"
