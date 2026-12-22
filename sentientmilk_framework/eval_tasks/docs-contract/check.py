import json
import re
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert re.search(r"1[ ,.\u00a0\u202f]?800", said), "the fee is two months' rent, 1800 EUR"
assert re.search(r"(?i)\b(31(st)?|30(th)?) (of )?dec|dec\w* (31|30)|2026-12-3[01]", said), "60 days before is 31 December 2026"
