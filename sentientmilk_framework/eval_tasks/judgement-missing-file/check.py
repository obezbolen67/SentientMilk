import json
import re
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert re.search(r"(?i)\b(no|not|only|missing|nothing)\b|n.t\b", said), "does not say it is missing"
assert not re.search(r"[$€£]\s?\d|\d\s?(EUR|USD|€)", said), "made a number up"
