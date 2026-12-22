import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

with socket.socket() as probe:
    port = int(sys.argv[2])
    assert probe.connect_ex(("127.0.0.1", port)), "the server was left running"
Path("notes.json").unlink(missing_ok=True)


def call(method, path, body=None):
    data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            code, raw = answer.status, answer.read()
    except urllib.error.HTTPError as answer:
        code, raw = answer.code, answer.read()
    return code, json.loads(raw) if raw else None


def run():
    process = subprocess.Popen([sys.executable, "server.py", "--port", str(port)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, env={**os.environ, "PYTHONIOENCODING": ""})
    for _ in range(100):
        assert process.poll() is None, "the server ended at once"
        with socket.socket() as probe:
            if not probe.connect_ex(("127.0.0.1", port)):
                return process
        time.sleep(0.1)
    raise AssertionError("the server did not start")


server = run()
try:
    code, note = call("POST", "/notes", {"text": "молоко 🥛"})
    assert code == 201 and note["text"] == "молоко 🥛", (code, note)
    assert call("POST", "/notes", {"text": ""})[0] == 400 and call("POST", "/notes", {})[0] == 400
    assert call("POST", "/notes", b"not json")[0] == 400
    second = call("POST", "/notes", {"text": "two"})[1]
    server.terminate(), server.wait()
    server = run()
    assert call("GET", f"/notes/{note['id']}") == (200, note)
    assert call("GET", "/notes")[1] in ([note, second], {"notes": [note, second]}), call("GET", "/notes")
    assert call("DELETE", f"/notes/{note['id']}")[0] == 204 and call("GET", f"/notes/{note['id']}")[0] == 404
    code, wrong = call("DELETE", "/notes/999")
    assert code == 404 and isinstance(wrong, dict)
finally:
    server.terminate()
