import json
import subprocess
import sys

sys.path.insert(0, ".")
import catalog
import prices


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


assert catalog.search("oat") == ["Oat"] and catalog.search("O") == ["Oat", "Soy", "Almond", "Whole"], catalog.search("O")
assert catalog.search("o", limit=2) == ["Oat", "Soy"] and catalog.found("rice") == "1 found", "later work is gone"
assert prices.PRICES["Almond"] == 2.6
log = git("log", "--format=%s").splitlines()
assert len(log) == 7 and log[1] == "Say how many were found", log
assert not [x for x in git("status", "--porcelain").splitlines() if "__pycache__" not in x], git("status", "--porcelain")
bad = git("log", "--format=%h", "--grep=Let search take a limit").split()[0]
said = " ".join(json.load(open(sys.argv[1], encoding="utf-8")))
assert "Let search take a limit" in said or bad[:7] in said, "the reply does not say which commit"
