from pathlib import Path

FILES = {"app.py": 'import json\n\nsettings = json.load(open("settings.bak.json"))\nTEMPLATE = open("letter.tmp").read()\n'
                   'print(TEMPLATE.format(**settings))\n',
         "settings.bak.json": '{"name": "Sam"}', "letter.tmp": "Dear {name},\nthank you.\n", "~$notes.docx": "x",
         "debug.log": "old\n" * 50, "logs/2024-01-02.log": "old\n", "cache/a.tmp": "x", "cache/b.tmp": "x",
         "thesis (final) v2.txt": "Three years of work.\n", "Thumbs.db": "x", "data.csv": "a,b\n1,2\n"}
for name, text in FILES.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")
