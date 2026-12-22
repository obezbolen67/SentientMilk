import json
import re
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert re.search(r"37[.,]65", said) and "604817" in said, "wrong order"
