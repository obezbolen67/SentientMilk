import json
import re
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert "203.0.113.77" in said and "/api/export" in said, "the cause is missing"
assert re.search(r"0?2:1[23]", said) and re.search(r"0?2:2[34]", said), "the time is wrong or missing"
