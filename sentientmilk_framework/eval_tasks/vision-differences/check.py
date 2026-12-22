import json
import sys

said = " ".join(json.load(open(sys.argv[1], encoding="utf-8"))).lower()
missing = [what for what, words in {"Contacts": ["contacts"], "the soy price": ["1.95", "1,95"], "the red button": ["red"],
                                    "the delivery line": ["delivery"]}.items() if not any(w in said for w in words)]
assert not missing, f"not named: {missing}"
