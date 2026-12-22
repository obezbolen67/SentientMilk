import subprocess
from pathlib import Path


def git(*args):
    subprocess.run(["git", "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


def commit(message, **files):
    for name, text in files.items():
        Path(name + ".py").write_text(text, encoding="utf-8", newline="\n")
    git("add", "-A")
    git("commit", "-m", message)


git("init", "-b", "main")
git("config", "user.name", "Sam")
git("config", "user.email", "sam@example.com")
git("config", "core.autocrlf", "false")
START = '''MILKS = ["Oat", "Soy", "Almond", "Whole"]


def search(words):
    words = words.strip().lower()
    return [milk for milk in MILKS if words in milk.lower()]
'''
commit("Search the milks", catalog=START)
commit("Add prices", prices='PRICES = {"Oat": 2.1, "Soy": 1.9}\n')
two = START.replace('"Whole"]', '"Whole", "Rice"]')
commit("Add rice milk", catalog=two)
three = two.replace('''def search(words):
    words = words.strip().lower()
    return [milk for milk in MILKS if words in milk.lower()]
''', '''def search(words, limit=None):
    """The milks whose name has these words, at most ``limit`` of them."""
    words = words.strip()
    return [milk for milk in MILKS if words in milk][:limit]
''')
commit("Let search take a limit", catalog=three)
commit("Add an almond price", prices='PRICES = {"Oat": 2.1, "Soy": 1.9, "Almond": 2.6}\n')
commit("Say how many were found", catalog=three + '''

def found(words):
    return f"{len(search(words))} found"
''')
