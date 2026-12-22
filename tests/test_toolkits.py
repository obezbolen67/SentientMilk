import base64
import io
import sys
import time
from types import SimpleNamespace

import pytest
import requests
from conftest import wait_for

from sentientmilk_framework import BrainError, permissions, toolkits
from sentientmilk_framework.toolkits import (
    RESULT_CAP,
    STOPPED_BY_USER,
    ToolContext,
    ToolError,
    cap,
    files,
    shell,
    todo,
    web,
)
from sentientmilk_framework.toolkits import memory as memory_kit


@pytest.fixture
def ctx(brain):
    run_id = brain.store.add_run("cli", "main", "turn", {}, status="working")
    profile = brain.brain.profile("cli", "main")
    return ToolContext(brain.brain, brain.store.run(run_id), profile, "call-1")


def test_reading_comes_in_numbered_windows(brain, ctx):
    (brain.work / "long.txt").write_text("\n".join(f"line {n}" for n in range(1, 1201)), encoding="utf-8")
    first = files.files_read.func(ctx, "long.txt")
    assert first.startswith("     1\tline 1") and "[Lines 1-500 of 1200. Continue with offset=501.]" in first
    later = files.files_read.func(ctx, "long.txt", offset=1190, limit=50)
    assert later.splitlines()[0] == "  1190\tline 1190" and later.endswith("[Lines 1190-1200 of 1200.]")
    assert "a" in files.files_read.func(ctx, ".")


def test_edits_need_a_unique_match_and_overwriting_a_fresh_read(brain, ctx):
    path = brain.work / "app.py"
    path.write_text("x = 1\ny = 1\n", encoding="utf-8")
    with pytest.raises(ToolError, match="2 times"):
        files.files_edit.func(ctx, "app.py", "= 1", "= 2")
    result = files.files_edit.func(ctx, "app.py", "x = 1", "x = 2")
    assert "     1\tx = 2" in result and path.read_text() == "x = 2\ny = 1\n"
    with pytest.raises(ToolError, match="Read"):  # an edit is not a look at the rest of it
        files.files_write.func(ctx, "app.py", "x = 3\n")
    files.files_read.func(ctx, "app.py")
    files.files_edit.func(ctx, "app.py", "y = 1", "y = 2")
    files.files_write.func(ctx, "app.py", "x = 3\n")
    path.write_text("changed = 1\n", encoding="utf-8")
    import os
    os.utime(path, ns=(1, 1))
    with pytest.raises(ToolError, match="changed since"):
        files.files_write.func(ctx, "app.py", "x = 4\n")


def test_edits_that_break_syntax_are_refused_and_nothing_changes(brain, ctx):
    path = brain.work / "ok.py"
    path.write_text("def f():\n    return 1\n", encoding="utf-8")
    files.files_read.func(ctx, "ok.py")
    with pytest.raises(ToolError, match="invalid") as caught:
        files.files_edit.func(ctx, "ok.py", "return 1", "return (1")
    assert "line" in str(caught.value) and path.read_text() == "def f():\n    return 1\n"
    with pytest.raises(ToolError, match="invalid"):
        files.files_write.func(ctx, "new.json", "{not json")
    assert not (brain.work / "new.json").exists()
    assert "Wrote" in files.files_write.func(ctx, "new.json", '{"a": 1}')


def test_a_file_keeps_its_windows_line_endings(brain, ctx):
    """She is shown plain lines, so her edits name plain lines: in a file with Windows line endings no edit of
    more than one line matched, and those that did mixed the endings (her log: 1 in 14 edits failed)."""
    path = brain.work / "a.txt"
    path.write_bytes(b"one\r\ntwo\r\nthree\r\n")
    files.files_read.func(ctx, "a.txt")
    shown = files.files_edit.func(ctx, "a.txt", "one\ntwo\n", "one\nnew\ntwo\n")
    assert path.read_bytes() == b"one\r\nnew\r\ntwo\r\nthree\r\n" and "     2\tnew\n" in shown
    files.files_write.func(ctx, "a.txt", "all\nnew\n")
    assert path.read_bytes() == b"all\r\nnew\r\n"
    path.write_bytes(b"a\nb\r\nc\n")  # mixed: what an edit does not touch stays as it was
    files.files_read.func(ctx, "a.txt")
    files.files_edit.func(ctx, "a.txt", "a\nb\nc", "a\nB\nc")
    assert path.read_bytes() == b"a\nB\nc\n"
    path.write_bytes(b"x = 1\r\ny\r\nx = 1\r\ny\r\n")
    files.files_read.func(ctx, "a.txt")
    files.files_edit.func(ctx, "a.txt", "x = 1\ny", "z", all=True)
    assert path.read_bytes() == b"z\r\nz\r\n"


def test_a_file_keeps_its_encoding(brain, ctx, monkeypatch):
    path = brain.work / "old.py"
    raw = "# -*- coding: cp1251 -*-\nname = 'Молоко'\nprice = 1\n".encode("cp1251")
    path.write_bytes(raw)
    assert "Молоко" in (shown := files.files_read.func(ctx, "old.py")) and "encoding is cp1251" in shown
    files.files_edit.func(ctx, "old.py", "price = 1", "price = 2  # гривні")
    assert path.read_bytes().decode("cp1251") == raw.decode("cp1251").replace("price = 1", "price = 2  # гривні")
    with pytest.raises(ToolError, match="cp1251, which has no"):
        files.files_edit.func(ctx, "old.py", "price = 2", "price = '🥛'")
    # one that does not say: the computer's code page is a guess, and she can name the right one
    monkeypatch.setattr(files.locale, "getpreferredencoding", lambda _=True: "cp1252")
    path = brain.work / "old.txt"
    path.write_bytes("Молоко\r\n".encode("cp1251"))
    assert "Молоко" not in files.files_read.func(ctx, "old.txt")
    assert "Молоко" in files.files_read.func(ctx, "old.txt", encoding="cp1251")
    files.files_edit.func(ctx, "old.txt", "Молоко", "Сир")
    assert path.read_bytes() == "Сир\r\n".encode("cp1251")
    # what Windows PowerShell's > writes, and a file with a UTF-8 mark
    for encoding in ("utf-16", "utf-8-sig"):
        path.write_bytes("Молоко\r\nСир".encode(encoding))
        ctx.store.update_session("cli", "main", "state", lambda state: {})
        assert "     1\tМолоко\n     2\tСир" in files.files_read.func(ctx, "old.txt")
        files.files_edit.func(ctx, "old.txt", "Сир", "Чай")
        assert path.read_bytes() == "Молоко\r\nЧай".encode(encoding)
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    assert "Чай" in files.files_search.func(ctx, "Чай")


def test_a_part_of_an_image_is_shown_close_up(brain, ctx):
    from PIL import Image

    picture = Image.new("RGB", (2000, 6000), "white")
    picture.paste("red", (100, 5000, 140, 5020))
    picture.save(brain.work / "long.png")

    def look(**arguments):
        result = files.files_read.func(ctx, "long.png", **arguments)
        with Image.open(io.BytesIO(base64.b64decode(result.images[0].split(",", 1)[1]))) as shown:
            return result.text, shown.convert("RGB")
    text, whole = look()
    assert "2000 x 6000 px" in text and "0.36 of its size" in text and whole.width * whole.height <= 1_600_000
    text, close = look(part="100,5000,40,20")
    assert "at 45 times its size" in text and close.size == (1788, 894)
    assert all(abs(a - b) < 6 for spot in ((5, 5), (1780, 890)) for a, b in zip(close.getpixel(spot), (255, 0, 0)))
    assert "part 1900,5900,100,100" in look(part="1900, 5900, 500, 500")[0]  # what of it there is
    for wrong in ("9000,0,10,10", "0,0,0,10", "A1"):
        with pytest.raises(ToolError, match="2000 x 6000 px"):
            look(part=wrong)


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
def test_a_table_is_shown_whatever_comes_after_it(brain, ctx):
    (brain.work / "milk.db").write_text("x")
    shown = shell.shell_run.func(ctx, "Get-ChildItem | Select-Object Name, Length; python -c 'exit(3)'")
    assert "milk.db" in shown and "exit code 3" in shown


def test_the_start_of_a_text_reads_as_the_whole_does():
    text = "Молоко, сир і чай\n" * 50
    for encoding in ("utf-8", "utf-16"):
        for size in range(200, 210):  # wherever it is cut
            assert files.text_of(text.encode(encoding)[:size], cut=True).startswith("Молоко, сир і чай\nМолоко")


def test_an_edit_that_misses_shows_the_closest_lines(brain, ctx):
    (brain.work / "a.py").write_text("def f():\n    a = 1\n    b = 2\n    return a\n\n\ndef g():\n    pass\n", encoding="utf-8")
    files.files_read.func(ctx, "a.py")
    with pytest.raises(ToolError) as caught:
        files.files_edit.func(ctx, "a.py", "  a = 1\n  b = 3\n  return a", "x")
    assert str(caught.value).endswith("The closest there is:\n     2\t    a = 1\n     3\t    b = 2\n     4\t    return a")
    with pytest.raises(ToolError, match="line numbers.$"):
        files.files_edit.func(ctx, "a.py", "nothing like it", "x")


def test_paths_outside_the_open_folders_are_refused(brain, ctx, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("no", encoding="utf-8")
    for call in (lambda: files.files_read.func(ctx, str(secret)), lambda: files.files_read.func(ctx, "../secret.txt"),
                 lambda: files.files_write.func(ctx, "../evil.txt", "x")):
        with pytest.raises(ToolError, match="outside the folders"):
            call()


def test_search_lists_every_match_and_find_globs(brain, ctx, monkeypatch):
    (brain.work / "src").mkdir()
    (brain.work / "src" / "a.py").write_text("import os\nTODO: fix\n", encoding="utf-8")
    (brain.work / "src" / "b.py").write_text("todo later\n", encoding="utf-8")
    (brain.work / ".git").mkdir()
    (brain.work / ".git" / "x").write_text("TODO hidden", encoding="utf-8")
    monkeypatch.setattr(files.shutil, "which", lambda name: None)  # the pure Python search
    found = files.files_search.func(ctx, "todo", ignore_case=True)
    assert found.splitlines() == ["src\\a.py:2: TODO: fix" if "\\" in found else "src/a.py:2: TODO: fix",
                                  "src\\b.py:1: todo later" if "\\" in found else "src/b.py:1: todo later"]
    assert "a.py" in files.files_find.func(ctx, "**/*.py")
    with pytest.raises(ToolError, match="Bad regular expression"):
        files.files_search.func(ctx, "foo(")


def test_big_results_are_saved_and_both_ends_kept(brain, ctx):
    text = "start " + "x" * (RESULT_CAP * 2) + " end"
    shown = cap(ctx, text)
    assert shown.startswith("start ") and shown.endswith(" end") and len(shown) < RESULT_CAP
    saved = shown.split("is saved in ", 1)[1].split(". ", 1)[0]
    assert open(saved, encoding="utf-8").read() == text
    assert "start" in files.files_read.func(ctx, saved, limit=1)  # saved outputs stay readable


def test_a_search_finds_every_match_and_only_the_users_stop_ends_it(brain, ctx, monkeypatch):
    """No caps: every match comes back (a long result goes to a file), however long the search takes."""
    for index in range(3):
        (brain.work / f"note{index}.txt").write_text("needle here\n" * 150, encoding="utf-8")
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    assert files.files_search.func(ctx, "needle").count("needle here") == 450
    ctx.attention.stop()
    with pytest.raises(ToolError, match="stopped"):
        files.files_search.func(ctx, "needle")


@pytest.mark.skipif(shell.shell_name("") != "powershell", reason="Windows PowerShell's own quirk")
def test_a_program_keeps_its_exit_code_when_its_warnings_are_redirected(brain, ctx):
    """Windows PowerShell makes `2>&1` lines of a program errors: $? turns false although the program
    exited 0. The exit code is the program's own."""
    (brain.work / "warn.py").write_text("import sys\nsys.stderr.write('a warning\\n')\nprint('done')\n"
                                        "sys.exit(int(sys.argv[1]))\n", encoding="utf-8")
    program = f'& "{sys.executable}" warn.py'
    assert shell.shell_run.func(ctx, f"{program} 0 2>&1 | Select-Object -Last 5").startswith("[exit code 0]")
    assert shell.shell_run.func(ctx, f"{program} 3 | Out-String").startswith("[exit code 3]")
    assert shell.shell_run.func(ctx, "Get-Item no-such-file").startswith("[exit code 1]")  # a cmdlet that failed
    assert shell.shell_run.func(ctx, "echo fine  # a comment at the end").startswith("[exit code 0]")


def test_text_goes_through_the_shell_as_it_is(brain, ctx):
    """Cyrillic, box characters and emoji crashed Python or came out as "?"; > wrote UTF-16; quotes in code were
    eaten by Windows PowerShell (19 of her commands)."""
    text = "Молоко ┌ 🥛 \"both\" 'ways' $HOME `x`"
    python = f'& "{sys.executable}"' if shell.shell_name("") == "powershell" else f'"{sys.executable}"'
    code = f"text = {text!r}\nprint(text)\nif True:\n    print('ok')\n"
    assert shell.shell_run.func(ctx, f"{python} -", stdin=code) == f"[exit code 0]\n{text}\nok"
    if shell.shell_name("") == "powershell":
        assert "Сир" in shell.shell_run.func(ctx, f"'Сир' | {python} -c 'import sys; print(sys.stdin.read())'")
        shell.shell_run.func(ctx, "'Сир' > out.txt")
        assert (brain.work / "out.txt").read_bytes() == "Сир\r\n".encode("utf-8-sig")
        for encoding in ("utf-8", "utf-16"):
            (brain.work / "in.txt").write_bytes("Чай".encode(encoding))
            assert "Чай" in shell.shell_run.func(ctx, "Get-Content in.txt")


def test_what_a_program_is_given_to_run_is_in_the_approval_and_the_rules(brain, ctx):
    shown = shell.shell_run.seen(brain.brain, ctx.run, {"command": "python -", "stdin": "import os", "cwd": "a"})
    assert shown == {"command": "python -\nimport os", "cwd": "a"}
    rules = {"allow": [permissions.always_rule(shell.shell_run, shown, None)], "ask": [], "deny": []}
    other = shell.shell_run.seen(brain.brain, ctx.run, {"command": "python -", "stdin": "import shutil"})
    assert permissions.decide(shell.shell_run, shown, rules) == "auto"
    assert permissions.decide(shell.shell_run, other, rules) == "ask"


def test_a_programs_output_shows_while_it_runs(brain, ctx):
    code = "import time\nprint('begun')\ntime.sleep(20)"
    python = f'& "{sys.executable}"' if shell.shell_name("") == "powershell" else f'"{sys.executable}"'
    job = started_job(shell.shell_run.func(ctx, f"{python} -", stdin=code, background=True))
    wait_for(lambda: "begun" in shell.shell_output.func(ctx, job))
    assert "is running" in shell.shell_output.func(ctx, job)
    shell.shell_stop.func(ctx, job)


def test_the_shells_label_says_when_script_files_are_off(monkeypatch):
    monkeypatch.setattr(shell, "scripts_off", lambda name: True)
    assert shell.label("powershell").startswith("Windows PowerShell 5.1 (") and "npm.cmd" in shell.label("powershell")
    monkeypatch.setattr(shell, "scripts_off", lambda name: False)
    assert "npm.cmd" not in shell.label("powershell") and "[datetimeoffset]" in shell.label("powershell")
    assert "stdin" in shell.label("powershell")
    assert shell.label("bash") == "bash"


def test_a_folder_that_cannot_be_followed_is_left_out_of_searches(brain, ctx, monkeypatch):
    """Windows refuses some links (WinError 448, an untrusted mount point) or access: the search goes on."""
    for folder in ("blocked", "open"):
        (brain.work / folder).mkdir()
        (brain.work / folder / "notes.txt").write_text("the needle", encoding="utf-8")
    real = files.Path.resolve

    def resolve(path, *args, **kwargs):
        if "blocked" in path.parts:
            raise OSError(22, "The path cannot be traversed because it contains an untrusted mount point")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(files.Path, "resolve", resolve)
    monkeypatch.setattr(files.shutil, "which", lambda name: None)  # the search that walks in Python
    found = files.files_search.func(ctx, "needle", ".")
    assert "open" in found and "blocked" not in found
    found = files.files_find.func(ctx, "**/notes.txt", ".")
    assert "open" in found and "blocked" not in found


def test_shell_runs_with_exit_codes_and_slow_commands_go_on_as_jobs(brain, ctx):
    assert shell.shell_run.func(ctx, "echo hello").startswith("[exit code 0]\nhello")
    assert "[exit code 3]" in shell.shell_run.func(ctx, "exit 3")
    assert not list(ctx.run_dir().glob("job-*.log"))  # finished commands leave no log behind
    slow = ("Write-Output begun; Start-Sleep -Seconds 4; Write-Output ended" if shell.shell_name("") == "powershell"
            else "echo begun; sleep 4; echo ended")
    started = time.time()
    result = shell.shell_run.func(ctx, slow, timeout=1)
    assert time.time() - started < 4  # the model gets control back; nothing is stopped
    assert "goes on as background job" in result and "called back" not in result  # the CLI calls nobody back
    job = int(result.split("background job ", 1)[1].split(".", 1)[0])
    assert "is running" in shell.shell_output.func(ctx, job)
    waited = shell.shell_output.func(ctx, job, wait=30)  # returns when the job ends, not after 30 s
    assert "begun" in waited and "ended" in waited and "finished, exit code 0" in waited
    assert time.time() - started < 15
    while not (notes := brain.store.events("cli", "main", types=("note",))) and time.time() - started < 30:
        time.sleep(0.1)  # written right after the job counts as finished
    assert f"Background job {job} finished with exit code 0" in notes[-1]["text"]


def test_an_app_that_calls_back_has_her_end_her_turn_instead_of_waiting_for_a_job(brain, monkeypatch):
    brain.client.declare_app("calls", name="Calls", toolkits=["shell"], callbacks=True)
    brain.client.update_session("calls", "main", cwd=str(brain.work), roots=[str(brain.work)])
    monkeypatch.setattr(toolkits, "CALLBACK_WAIT", 1)
    run_id = brain.store.add_run("calls", "main", "turn", {}, status="working")
    ctx = ToolContext(brain.brain, brain.store.run(run_id), brain.brain.profile("calls", "main"), "call-1")
    slow = "Start-Sleep -Seconds 30" if shell.shell_name("") == "powershell" else "sleep 30"
    started = shell.shell_run.func(ctx, "echo working", background=True)
    assert "called back when it ends" in started and "End your turn" in started
    result = shell.shell_run.func(ctx, slow, timeout=1)
    assert "called back when it ends" in result and "End your turn" in result
    job = int(result.split("background job ", 1)[1].split(" ", 1)[0].rstrip(".,"))
    started = time.time()
    waited = shell.shell_output.func(ctx, job, wait=600)
    assert time.time() - started < 5 and f"job {job} is running" in waited and "called back" in waited
    task = ToolContext(brain.brain, {**ctx.run, "kind": "task"}, ctx.profile, "call-2")  # nobody calls a task back
    started = time.time()
    shell.shell_output.func(task, job, wait=3)
    assert time.time() - started >= 2.5
    shell.shell_stop.func(ctx, job)


def started_job(text):
    return int(text.split()[2].rstrip(".;"))


def job_news(brain, job):
    return [n for n in brain.store.notifications("cli") if n["type"] == "job.finished" and n["data"]["job"] == job]


def test_background_jobs_report_when_they_end(brain, ctx):
    started = shell.shell_run.func(ctx, "echo working", background=True)
    job = started_job(started)
    wait_for(lambda: brain.store.job(job)["status"] == "finished", 30)
    assert "working" in shell.shell_output.func(ctx, job)
    # the job is marked finished first, then noted; her turn still works, so it reads the note itself
    notes = wait_for(lambda: [n for n in brain.store.events("cli", "main", types=("note",)) if f"job {job}" in n["text"]])
    assert f"Background job {job} finished with exit code 0" in notes[-1]["text"]
    time.sleep(1)
    assert not job_news(brain, job)
    brain.store.update_run(ctx.run["id"], status="completed")  # the turn ended without a step after the note
    assert wait_for(lambda: job_news(brain, job))  # so the app calls her back


def test_a_job_she_saw_end_in_her_turn_does_not_call_her_back(brain, ctx):
    job = started_job(shell.shell_run.func(ctx, "echo working", background=True))
    wait_for(lambda: [n for n in brain.store.events("cli", "main", types=("note",)) if f"job {job}" in n["text"]])
    brain.store.add_event("cli", "main", ctx.run["id"], "assistant",  # her next step read the note
                          {"message": {"role": "assistant", "content": "The command finished."}})
    brain.store.update_run(ctx.run["id"], status="completed")
    time.sleep(1.5)
    assert not job_news(brain, job)


def test_a_job_that_ends_while_she_is_idle_calls_her_back_at_once(brain, ctx):
    brain.store.update_run(ctx.run["id"], status="completed")
    job = started_job(shell.shell_run.func(ctx, "echo working", background=True))
    assert wait_for(lambda: job_news(brain, job))


def test_an_app_lists_its_jobs_and_stops_one(brain, ctx):
    wait = "Start-Sleep -Seconds 30" if shell.shell_name("") == "powershell" else "sleep 30"
    started = shell.shell_run.func(ctx, f"echo first; echo 'second line'; {wait}", background=True)
    job = int(started.split()[2].rstrip("."))
    old = brain.store.add_job(None, "cli", "main", "echo old", str(brain.work), str(brain.work / "old.log"))
    brain.store.update_job(old, status="finished", exit_code=0, ended=time.time() - 3600)
    brain.store.add_job(None, "milk", "main", "echo theirs", str(brain.work), str(brain.work / "theirs.log"))
    recent = time.time() - 600
    [listed] = wait_for(lambda: [j for j in brain.client.jobs("cli", since=recent) if j["last"] == "second line"])
    assert [j["id"] for j in brain.client.jobs("cli", since=recent)] == [job]  # not the old one, not another app's
    assert (listed["session"], listed["status"]) == ("main", "running")
    assert "echo first" in listed["command"] and "log" not in listed
    shell.QUIET, quiet = 0, shell.QUIET  # a job that writes nothing says so: slow or stuck is hers to judge
    try:
        assert "No new output for " in shell.shell_output.func(ctx, job)
    finally:
        shell.QUIET = quiet
    assert brain.client.stop_job(job)["message"] == f"Stopped job {job}."
    wait_for(lambda: brain.store.job(job)["status"] == "stopped", 30)
    assert brain.client.jobs("cli", since=recent)[0]["status"] == "stopped"  # it ended just now: still listed
    assert "is not running (stopped)" in brain.client.stop_job(job)["message"]
    with pytest.raises(BrainError):
        brain.client.stop_job(9999)


def test_web_pages_become_text_and_search_needs_a_key(brain, ctx, monkeypatch):
    html = ("<html><head><title>Hi</title><script>var x=1</script></head>"
            "<body><h1>Title</h1><p>First &amp; second, Київ</p></body></html>").encode()

    def get(url, **kwargs):
        raw = SimpleNamespace(read=lambda n=None, decode_content=True: html)
        return SimpleNamespace(raw=raw, status_code=200, headers={"Content-Type": "text/html"},
                               encoding="ISO-8859-1",  # what requests says of a page that names none
                               url=url, close=lambda: None)

    monkeypatch.setattr(requests, "get", get)
    page = web.web_fetch.func(ctx, "https://example.com/")
    assert page.startswith("Hi\nhttps://example.com/") and "First & second, Київ" in page and "var x" not in page
    with pytest.raises(ToolError, match="web_search_key"):
        web.web_search.func(ctx, "news")


def test_todo_and_memory_belong_to_their_session(brain, ctx):
    shown = todo.todo_write.func(ctx, [{"text": "plan", "status": "done"}, {"text": "build", "status": "doing"}])
    assert shown == "1. [x] plan\n2. [>] build"
    assert brain.store.session("cli", "main")["state"]["todo"][1] == {"text": "build", "status": "doing"}
    # the words models are used to mean the same (8 of her 38 calls were refused for them)
    assert todo.todo_write.func(ctx, [{"text": "plan", "status": "completed"}, {"text": "build", "status": "in_progress"},
                                      {"text": "ship", "status": "todo"}]) == "1. [x] plan\n2. [>] build\n3. [ ] ship"
    assert memory_kit.memory_save.func(ctx, "name", "Tester") == "Remembered for this chat: name: Tester"
    assert brain.store.session("cli", "main")["state"]["session_memory"] == {"name": "Tester"}
    assert memory_kit.memory_forget.func(ctx, "name") == "Forgot name for this chat."
    assert brain.store.session("cli", "main")["state"]["session_memory"] == {}


def test_permission_rules_deny_then_ask_then_allow():
    tool = SimpleNamespace(name="shell_run", rule_arg="command", policy="ask")
    rules = permissions.merge({"allow": ["shell_run(git *)"]}, {"deny": ["shell_run(git push*)"]})
    assert permissions.decide(tool, {"command": "git status"}, rules) == "auto"
    assert permissions.decide(tool, {"command": "git push origin"}, rules) == "off"
    assert permissions.decide(tool, {"command": "rm -rf /"}, rules) == "ask"
    edit = SimpleNamespace(name="files_edit", rule_arg="path", policy="ask")
    assert permissions.decide(edit, {"path": "src/a.py"}, {"allow": ["files_edit(C:/work/**)"]}, cwd="C:/work") == "auto"
    assert permissions.removed("mcp__github__push", {"deny": ["mcp__github__*"]})
    assert not permissions.removed("shell_run", {"deny": ["shell_run(rm *)"]})


def test_sentientmilks_own_folder_is_closed_to_the_file_tools(brain, tmp_path, monkeypatch):
    brain.client.update_session("cli", "main", roots=[str(tmp_path)], cwd=str(tmp_path))  # holds the brain's home
    run_id = brain.store.add_run("cli", "main", "turn", {}, status="working")
    ctx = ToolContext(brain.brain, brain.store.run(run_id), brain.brain.profile("cli", "main"), "call-1")
    (brain.work / "notes.txt").write_text("sk-test-secret is not here", encoding="utf-8")
    for call in (lambda: files.files_read.func(ctx, str(brain.home / "config.json")),
                 lambda: files.files_write.func(ctx, str(brain.home / "plugins.json"), "{}"),
                 lambda: files.files_find.func(ctx, "*", str(brain.home))):
        with pytest.raises(ToolError, match="SentientMilk's own folder"):
            call()
    monkeypatch.setattr(files.shutil, "which", lambda name: None)  # the search without ripgrep walks every folder
    found = files.files_search.func(ctx, "sk-test-secret", ".")
    assert "notes.txt" in found and "config.json" not in found  # the key in its config stays out
    assert "config.json" not in files.files_find.func(ctx, "**/*.json", ".")
    saved = ctx.save_output("a long output", "out")
    assert "a long output" in files.files_read.func(ctx, str(saved))  # its saved outputs stay readable


@pytest.mark.parametrize("ripgrep", [False, True])
def test_a_stopped_search_says_how_far_it_got(brain, ctx, monkeypatch, ripgrep):
    # the audit (finding 12): a search of the user's whole home folder was stopped, its receipt said only that it
    # was, and she told the user she had read every Python file on the disk
    for index in range(3):
        (brain.work / f"note{index}.txt").write_text("needle here\n", encoding="utf-8")
    if not ripgrep:
        monkeypatch.setattr(files.shutil, "which", lambda name: None)
        seen = []
        real = files._read_text

        def reading(file):  # the user stops it as the second file is read
            seen.append(file)
            if len(seen) == 2:
                ctx.attention.stop()
            return real(file)
        monkeypatch.setattr(files, "_read_text", reading)
    else:  # ripgrep, as it runs: it has printed three matches and goes on searching when the user stops it
        killed = []

        class Ripgrep:
            def __init__(self, command, **kwargs):
                self.args = command

            def communicate(self, timeout=None):
                if not killed:
                    ctx.attention.stop()
                    raise files.subprocess.TimeoutExpired(self.args, timeout)
                return "".join(f"{brain.work / f'note{n}.txt'}:1:needle here\n" for n in range(3)), ""

            def kill(self):
                killed.append(True)
        monkeypatch.setattr(files.shutil, "which", lambda name: "rg")
        monkeypatch.setattr(files.subprocess, "Popen", Ripgrep)
    with pytest.raises(ToolError) as stopped:
        files.files_search.func(ctx, "needle")
    told = str(stopped.value)
    assert told.startswith(STOPPED_BY_USER) and str(brain.work) in told and "needle here" in told
    assert ("2 files" in told) if not ripgrep else ("3 matches" in told)
