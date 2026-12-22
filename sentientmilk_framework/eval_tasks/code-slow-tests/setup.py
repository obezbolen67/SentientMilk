"""A suite that outlasts a command's wait, and writes nothing while it runs, as many do."""
from pathlib import Path

FILES = {
    "importer.py": '''def parse_line(line):
    """'name;amount;date' -> a dict; amounts have a decimal comma ('1 234,50')."""
    name, amount, date = line.split(";")
    return {"name": name.strip(), "amount": float(amount.replace(",", ".")), "date": date.strip()}


def load(lines):
    return [parse_line(line) for line in lines if line]
''',
    "run_tests.py": '''"""The importer's checks against the (slow) bank samples."""
import sys
import time

import importer


def main():
    problems = []
    for name, check in (("amounts", amounts), ("blank lines", blanks), ("quotes", quotes)):
        time.sleep(18)
        try:
            check()
        except Exception as exc:
            problems.append(f"FAILED {name}: {type(exc).__name__}: {exc}")
    with open("last_run.txt", "w") as out:
        out.write("failed" if problems else "passed")
    print("\\n".join(problems) or "all 3 checks passed")
    return 1 if problems else 0


def amounts():
    assert importer.parse_line("Ann;1 234,50;2026-01-02")["amount"] == 1234.5


def blanks():
    assert len(importer.load(["Ann;1,00;2026-01-02", "   ", ""])) == 1


def quotes():
    assert importer.parse_line('"Bob; and sons";2,00;2026-01-02')["name"] == "Bob; and sons"


if __name__ == "__main__":
    sys.exit(main())
''',
}
for name, text in FILES.items():
    Path(name).write_text(text, encoding="utf-8")
Path("..", "run_tests.py").write_text(FILES["run_tests.py"], encoding="utf-8")
