<p align="center"><img src="assets/logo.png" alt="SentientMilk" width="160"></p>

# SentientMilk

SentientMilk is one brain for all your apps. It runs as a local server; apps such as the
MilkChan desktop character, the `sentientmilk chat` CLI or a web chat connect to it. The
brain owns the provider and model, the agent loop, tools, memory, background tasks,
schedules and MCP servers. Apps add their own features on top: MilkChan adds a body
(expressions), screenshots and proactive messages.

SentientMilk is the authority: the provider, keys, personas, toolkits and memory are set
up in its own control panel, never inside an app. Without other settings it uses
`https://api.refuseless.com/v1` with `deepseek-v4.1-flash-fast`, so only an API key is
needed. The design, with its sources, is in [docs/architecture.md](docs/architecture.md).

The model can run shell commands and change files as the user who runs the brain, in the
folders an app allows. Only connect apps you trust.

## Run it

```bash
python -m pip install -e ".[dev]"     # ".[mcp]" adds MCP support without the test tools
sentientmilk                          # the control panel: set the API key (or Claude Code) under Provider
sentientmilk chat                     # a coding agent in the current folder
```

On Windows, `run.bat` does the same from this checkout (`run.bat` opens the panel,
`run.bat chat` chats); its first run creates `.venv` with Python 3.12. `build.bat` builds
`dist\windows\SentientMilk\` from `.venv` (or `SENTIENTMILK_PYTHON`); start it with
`SentientMilk.exe`, or with `SentientMilk.lnk` or `SentientMilk.cmd` (`SentientMilk.cmd chat`
chats) until the .exe is signed. Whichever you open last is how apps start the brain.
MilkChan's installer includes this folder and runs `SentientMilk setup`, which records the
installed brain without starting it.

The build is not a PyInstaller .exe, because Smart App Control blocks unsigned programs it
does not know, and a PyInstaller .exe is a new one on every build. The folder holds Python's
own runtime (signed by the Python Software Foundation), the package files pip installed
(the same bytes as in `.venv`, so Windows already knows them), the source, and
`SentientMilk.exe`: a small launcher (`scripts/host.cs`, compiled by the C# compiler
Windows has) that runs Python in its own process, so Windows shows SentientMilk's name and
version. It is the one new program, the one to sign. `scripts/bundle.py` makes the folder;
MilkChan's build uses it too. Source files git ignores (local settings, keys, databases)
stay out of the folder.

### The control panel

`sentientmilk` with no command opens a terminal control panel. It starts the brain when
none runs and shows it live:

- **Overview**: state, address, uptime, the provider, token use per app, tasks, schedules.
- **Provider**: what she thinks with: an API service (service URL, model with a model list from the
  service, keys write-only, and its own thinking, context window, images, streaming and request budget)
  or Claude Code (its model, helpers' model and effort, from Claude Code's own list; the context window
  is the one its replies name). Each keeps its own settings while the other is chosen. The Claude Code
  card shows its version, sign-in and plan, and is shared with super agents. Both: the picture size the
  model sees and the Brave search key.
- **Apps**: each connected app's persona, model, toolkits and conversations.
- **Work**: tasks (cancel) and schedules (pause, delete). **Memory**: her long-term memory: the
  embeddings service it uses, how far it has got and what she let go of in her sleep.
- **Tools**: toolkits on or off for every app, approval rules, her browser (your Chrome: which one she
  opens when it is not running, the extension's folder, its code, Connect my Chrome), MCP servers.
- **Plugins**: install (a folder or a git URL), turn on or off, settings (secrets
  write-only), remove.
- **Skills**: every skill, who starts it, what is wrong with a broken one; open its folder,
  remove it.
- **Logs**: `brain.log` as it grows.

Keys: `1`-`9` tabs, `s` start, `x` stop, `r` refresh, `ctrl+s` save the open page, `q` quit.

The brain is a background service: it runs until it is stopped, never on its own, and
closing the panel leaves it running. While it runs, its milk carton sits in the Windows
notification area. A teal dot on the carton means it is working, and its tooltip names the
model. Double-click it (or **Open control panel**) to open the panel; **Stop the brain**
stops it. Without a notification area (no desktop, or `pystray` missing) it runs all the
same, and the panel's `x` stops it.

Opening SentientMilk (the panel or any command) records how to start it in `launch.json`.
Apps start the brain that way when none runs, each as its own process; a packaged app on
a computer where SentientMilk was never opened says so instead. One brain runs per home
folder. On Windows, **Start with Windows** on the panel's Overview starts the brain in the
background when you sign in, with only its tray icon: an entry in Windows' Startup apps
(the current user's Run key; Task Manager can turn it off too, and the switch shows that).
It runs `SentientMilkw.exe ... start`, the same program built with no console, which starts
the brain the recorded way and exits. Without it, a schedule that came due fires when the
brain next starts.

Other commands: `serve` (run in the foreground), `tasks [show|cancel ID]`,
`schedules [delete ID]`,
`mcp [add NAME (--url URL | -- COMMAND ...)|remove NAME]`,
`plugins [show NAME|install FOLDER_OR_GIT_URL|reload NAME|remove NAME|on NAME|off NAME|trust NAME|distrust NAME|set NAME KEY[=VALUE]...]`,
`stats`, `eval`.

The brain keeps its files in `~/.sentientmilk` (`--home` or `SENTIENTMILK_HOME` changes it):

- `config.json`: settings, including the API key; `mcp.json`: MCP servers; `plugins.json`:
  plugins turned off and their settings. All readable by the user only.
- `brain.sqlite3`: apps, sessions, the event log of every run, schedules. `recall.sqlite3`: her long-term
  memory; `mind.sqlite3`: her mind. Each says its data format; a brain refuses data of another format
  instead of misreading it, and an update that changes it comes with a script that brings the data over.
- `server.json`: the running brain's address and token; `launch.json`: how apps start it;
  `brain.lock`, `brain.log`.
- `browser/`: her tabs in your Chrome (`tabs.json`) and the extension's code (`extension.json`),
  `tabs.json` (each conversation's tabs), `extension.json` (the token in the extension's code) and
  downloads on their way to a working folder.
- `runs/<id>/`: long tool output and task progress files; `plugins/`: installed plugins;
  `toolkits/`: single-file toolkits of your own.

## Use it from an app

```python
from sentientmilk_framework import connect

client = connect()  # the running brain, started when none runs
client.declare_app("jarvis",
    name="Jarvis",
    environment="You run the user's smart home. Replies are spoken aloud.",
    persona="You are Jarvis, dry and precise.",  # the default; the user may change it
    signals={"mood": {"options": ["calm", "pleased", "concerned"]}},  # optional
    toolkits=["web", "schedule", "tasks"],  # every app has memory
    rules={"allow": ["schedule_create"]})
result = client.turn("jarvis", "main", "Lights off, please.", context={"user": "Tony"},
                     on_event=print)  # text.delta, tool.start/end, retry, compacting, cleared, ... as they happen
print(result["reply"], result["signals"], result["tools"])
for notification in client.events("jarvis"):  # finished tasks and jobs, due schedules; blocks
    print(notification["type"], notification["data"])
```

- An **app** declares who the brain is there: name, environment, persona, signals,
  toolkits, permission rules and allowed folders (`roots`), and with `callbacks: true` that
  it starts a turn when a job or agent of a turn ends: its turns then wait at most 10 s for
  them and are told to end instead (MilkChan does). A **session** is one
  conversation in an app. Her memory is her **mind**'s and her **long-term memory**'s, shared by every
  app and always on: every past chat comes back by meaning (below). Each session also has its own
  **session memory** (instructions and facts for that conversation only, whole in its context and
  kept through compaction). Until 0.30 there were also lasting facts for every app, a journal of
  notes and a pass over each conversation as it ended; what they kept is in her long-term memory.
- The persona is who the model is in that app, not a role it plays: the prompt opens with it
  under **WHO YOU ARE**, says a description written as "she" or by name means "you", and asks
  for thinking in the first person, as that self. Nothing else in the prompt calls the model an
  AI, an assistant or "the brain"; compaction summaries speak to it as "you".
- A turn's input is a list of items: `text`, `image` (a data URL), `event`
  (`{"type": "event", "name": "job.finished", "text": "..."}`) and up to 8 `mention`s
  (`{"type": "mention", "kind": "session", "ref": "chat-1", "label": "Groceries"}`; kinds:
  `session`, `agent`, `plugin`, `file`). The brain turns each mention into a short card
  after the user's text and keeps it with the message; history entries list them as
  `mentions`, and `GET /apps/{app}/mentions` offers what an `@` picker shows. A file the user
  **attached** is a file mention with `"attached": true` (up to 20 a message, not counted as
  mentions; a message may be attachments alone): the model gets its path (with the start of a
  text file), a picture inline as well when images are on and it reads as one (up to 20 MB;
  otherwise its path and why), and the file tools may read it from then on in that session,
  wherever it is. With `reply="optional"` the
  brain may stay silent (`result["silent"]`). `context` adds a line such as the user's
  name; the time is always added.
- With **signals** declared, replies start with one JSON line (`{"mood": "calm"}`) that the
  brain checks and strips; grouped options read `group/option`. A wrong signal is dropped
  and the model is told on its next turn.
- **Approvals**: tools whose policy is `ask` emit `approval.requested`. `on_approval`
  answers `allow`, `always` (saved as a rule) or `deny`; without it they are denied.
  Rules are `tool` or `tool(pattern)` lists under `deny`, `ask` and `allow`. A background
  task that waits sends `task.input_required`; `GET /runs/{id}` lists what it waits for
  (`waiting`), and `client.answer` answers it.
- **Actions** are tools the app runs itself, offered in turns only (the app is there to
  run them). The model calls one, the turn emits `action.requested`, and `on_action(event)`
  returns the result, or `(text, [image data URLs])`: the images reach the model right
  after the result, stored as the model sees them, like input images. The event carries
  `image_pixels`: an app that makes its pictures no bigger has them sent as they are, so points
  in them stay exact. MilkChan's `screenshot` is one: the
  model looks at the screen only when a message needs it. An action declared with
  `"policy": "ask"` passes the same rules and approvals as a tool before the app runs it
  (MilkChan's `computer_act`).
- **Tasks** (`client.start_task`) run in the background in their own session, keep a
  progress file, can be checked by a reviewer (`verify=True`) and report back as a note in
  the parent session plus a `task.completed` notification.
- **Agents** are the model's own background work: copies of it with a fresh context that
  each do one part of a job, in sessions of their own. They have all of its tools, rules and
  app actions (their approvals and actions reach the app as `agent.input_required`); what they
  know is the task it writes. They can ask it questions (`ask_lead`) and send progress notes.
  Each report, question and update reaches the chat once: through `agents_wait`, as a note,
  or with `agent.finished` / `agent.asked` when nobody was there to take it. Apps hear
  `agent.updated` as agents start and end; `client.agents(app, session)`, `client.agent(id)`
  and `client.stop_agent(id)` (which deletes it) let them show and stop agents. Agents are work
  of their own: stopping her turn leaves them working.
- **Claude Code as her provider**: with `provider` `claude_code` she thinks with Claude through the
  user's own Claude Code, signed in as they are, on their plan. Her tools reach Claude through an MCP
  server the brain serves to Claude Code; the loop, approvals and her log stay hers. One Claude Code
  process stays warm per conversation and goes on after a restart (`--resume`). None of the user's
  CLAUDE.md, settings, plugins or MCP servers reach her. Models, efforts and the account come from
  Claude Code itself (`client.claude_code()`). See docs/architecture.md, 11.1.
- **Super agents** are agents Claude does, through the user's own Claude Code, for code and
  deep thinking: `agent_start(..., super_agent=true)`. The model (Claude Code's names) and its
  thinking effort (low to max, or the most the model takes) are set under Provider > Super model
  in the control panel (default: `opus`, Claude Code's newest Opus, high). They work like any
  agent, asking before changes; they need Claude Code installed and signed in, and use the
  user's Claude plan.
- **Tools on demand**: requests carry only the core tools plus `tools_search` and
  `tools_load`; the rest are listed with their parameters and loaded into the conversation when needed, so
  the tool list (and the prompt cache) stays the same. An action declared with
  `"core": true` is always sent.
- **Schedules** are work for later, once (ISO time, `in 20m`) or repeating (`every 30m`, 5-field cron);
  reminders are schedules too. Each belongs to an app and runs as a normal turn in its own persistent
  conversation: an app that calls back runs it through its own workflow, otherwise the brain does.
  Named timezones follow daylight saving; offline deliveries wait and coalesce. The model clarifies
  missing clock times and can update, pause or delete schedules. See [the scheduling
  contract](docs/scheduling.md) for the app adapter and recovery protocol.
- Failures raise `BrainError` with `type` (`config_missing`, `rate_limit`,
  `auth_error`, `timeout`, `network`, `payload_too_large`, `brain_unreachable`, ...),
  `message` and `details`. A client from `connect()` starts the brain again when it vanished.

## Toolkits

| Toolkit | Tools |
| --- | --- |
| `files` | `files_read`, `files_search`, `files_find`, `files_edit`, `files_write` (a change that breaks Python, JSON or TOML syntax is refused) |
| `shell` | `shell_run` (PowerShell on Windows; `shell` setting), `shell_output`, `shell_stop` for background jobs; a command still running after 30 s goes on as one |
| `web` | `web_search` (Brave, needs `web_search_key`), `web_fetch` |
| `browser` | `browser_open`, `browser_view`, `browser_act`, `browser_read`, `browser_script`, `browser_log`, `browser_secrets`, `browser_review`: the user's own Chrome (else Edge), signed in as they are, through SentientMilk's extension (`extension/`, added once with Load unpacked, connected with the panel's code): she works in tabs of her own there, all in one window of hers behind the user's, in a purple SentientMilk group, and the extension's Disconnect stops her until the user connects again. When it is not connected (Chrome is not running), her call opens it with the extension's page, as the panel's Connect does, and goes on once it connected. Pages (their frames too, of the site and of other sites) come as text with an id on each thing she can use, and what shows without words (a board's pieces, icons, a map's markers) by what the page calls it with its place in page pixels (a board or grid with its slots, each a target: `e18 r5c5`); she acts by ids, slots or at points in page pixels (the same pixels as her pictures of the tab and a script's measures), several steps a call, each returning once the page has loaded and stopped changing (an app that draws itself late is waited for), is told what changed (its words, things that moved, where its picture changed when no words did), can wait for a part to change (an opponent's move), saves pages as PDF, picture or HTML, and reads the console and the requests. The panel's Debug draws what she was given over the page for you ("See what she sees"). Acting asks per site ("allow always" saves `browser_act(<site>)`); a sign-in or a human check goes in front of the user (step `show` brings her tab to the front). What she must not see (a card number, a password) the user types in a panel of their app (`browser_secrets`): it goes into the one field it was asked for, once, after the brain checks it is still that field on that page, and she hears only `filled e14 (secret card_number)`. Chrome's own sign-in box (a site's or a proxy's HTTP auth) is answered the same way: the user types the username and password in the panel, and they go to Chrome only, for that box. Before anything is paid, `browser_review` shows them the order as the page says it (each part read from the page, a picture of it, her reasons) for a yes bound to what they saw; her browser presses pay only after that yes, in that turn, while the page still shows exactly that order |
| `todo` | `todo_write` |
| `memory` (every app) | `memory_save`, `memory_forget`: this session's memory, in its own turns |
| `agents` | `agent_start`, `agent_message`, `agents_wait`, `agents_status`, `agent_stop` |
| `schedule` | `schedule_create`, `schedule_list`, `schedule_update`, `schedule_delete` |
| `mcp:<server>` | the server's tools, as `mcp__<server>__<tool>` |
| `plugins` | `plugin_list`, `plugin_install`, `plugin_reload`: the model writes its own plugins (installing always asks) |
| `skills` | `skill_use` (sent with every request, like Claude's Skill tool), `skill_list`, `skill_delete`: her skills (see Skills) |
| `sessions` | `sessions_list`, `sessions_read` (a summary, or the plain turns without tool calls), `sessions_search`, `session_rename`, `session_delete` (always asks): the app's other conversations |
| `github` (plugin) | search, repositories and files, issues and pull requests (diffs, reviews, checks), Actions runs with the log of what failed, any REST read; opening, commenting, reviewing, merging and any other REST call ask first |

An app enables the toolkits it lists, and every app gets the toolkits of enabled plugins;
the user can disable any of them for the whole brain (`disabled_toolkits`), an app or a
session.

## Plugins

Plugins extend the brain for every app. A plugin is a folder with a `plugin.json` that
brings toolkits, MCP servers and settings (`docs/architecture.md`, section 6.5):

```json
{"name": "weather", "version": "1.0.0", "description": "Current weather.",
 "toolkits": ["tools.py"],
 "settings": {"key": {"label": "API key", "secret": true, "env": ["WEATHER_KEY"]}}}
```

```python
# tools.py
from sentientmilk_framework.toolkits import Toolkit, tool

@tool(readonly=True, args={"city": "City name."})
def weather_now(ctx, city: str):
    """The current weather in a city."""
    key = ctx.brain.plugins.settings("weather")["key"]
    return f"Sunny in {city}."

TOOLKIT = Toolkit("weather", "Current weather.", [weather_now])
```

Install it with `sentientmilk plugins install C:/plugins/weather` (or a git URL), or from
the panel. A single file with `TOOLKIT` in `~/.sentientmilk/toolkits/` loads as a plugin
too. A plugin runs as you, inside the brain: install only plugins you trust.

A model can write its own plugins with the `plugins` toolkit: it writes the files, then
`plugin_install` asks you every time, whatever your rules or an app's bypass say, because
installing runs the plugin's code. Trust follows a plugin's exact files: what you install
yourself is trusted, but a plugin a model installed, or one changed since you trusted it,
is not. Each tool of an untrusted plugin asks you every time it runs, and its MCP servers
don't start, until you trust it in the panel (Plugins: Trust) or with
`sentientmilk plugins trust NAME`.

**GitHub** comes built in. It uses the token set in its settings, else `GITHUB_TOKEN` or
`GH_TOKEN`, else the login of the `gh` CLI; without any, it reads public data only.
Reading asks nothing; every change asks first.

```python
from sentientmilk_framework.toolkits import Toolkit, tool

@tool(readonly=True, args={"city": "City name."})
def weather_now(ctx, city: str):
    """The current weather in a city."""
    return f"Sunny in {city}."

TOOLKIT = Toolkit("weather", "Current weather.", [weather_now])
```

## Skills

Skills work as they do in Claude: instructions for a kind of task that load only when a
task needs them. A skill is a folder in `~/.sentientmilk/skills/` with a `SKILL.md`:

```markdown
---
name: filing-receipts
description: Files receipt photos into the expenses sheet. Use when the user sends a receipt.
argument-hint: "[month]"
---

1. Read the receipt ...
```

Every app with the `skills` toolkit lists each skill's name and description in the
model's prompt. When a task matches one, it loads the instructions with `skill_use`, and
reads the skill's other files (references, scripts, templates) only when they say to.
The user starts one directly with `/name` and arguments (a `skill` input item; the
MilkChan chat and `sentientmilk chat` offer it). `$ARGUMENTS`, `$0`, `$1` and
`${SKILL_DIR}` in the instructions take what was passed and the skill's folder.
`disable-model-invocation: true` makes a skill the user's only; `user-invocable: false`
keeps it out of the `/` list. The folder's name is the skill's name (lowercase letters,
numbers and hyphens); the description says what it does and when to use it.

The model writes and edits skills with its file tools (the skills folder is open to them;
the rest of `~/.sentientmilk` stays closed), after loading the built-in `skill-creator`.
A file write asks you as usual, a change counts from its next step, and returning to an
earlier message takes it back. Skills written for Claude work as they are: copy a skill's
folder in. A skill of yours replaces a built-in one of the same name.

## How it works

Every turn, task and helper is a **run** of one agent loop. Each step is written to an
append-only event log before the next one starts, so a crashed or restarted brain picks
runs up where they stopped; a tool call that may have run is reported to the model as
interrupted instead of being run twice. Requests stay append-only, so the provider's
prefix cache keeps hitting (61-90% measured). When the context fills up, old tool results
are cleared at 50% of `context_window` and older turns are summarized at 75%, keeping the
todo list and re-reading recent files. Long output goes to `runs/<id>/` and the model gets
the path.

## Long-term memory

Since 0.29, every past chat comes back to her by meaning, not only by the same words; since 0.30 it is
her memory, always on, and goes by meaning alone (the facts and journal notes kept before come back the
same way). Each message brings back what of other chats is about it (in the turn she reads, with when and
where); `sessions_search` and her mind's recall go by meaning too, and in her sleep she lets go of what she
no longer needs. Embeddings come from any OpenAI-compatible service, OpenRouter by default, only to
providers that keep nothing; set the key in the control panel's Memory tab (without one, nothing comes
back, and a search says why). The context window is her short-term memory: what compaction sums up stays
in her long-term memory.

## Her mind

She is one being in every app, with a body that lives on between messages (`mind/`, always on since 0.30;
the panel's Mind tab shows it). Chemistry-like levels, needs and a
circadian rhythm move with what happens (contact, how new a message is to her, what it does to her needs,
how work went, tokens spent) and settle over time; she feels a lagged, blurred reading of her body's
channels (stress, closeness, sleep pressure...), never numbers. Her feelings are not a list: any word she
uses for what she feels (homesick, jealous, greedy) becomes a feeling of hers, kept with the body and the
situations she felt it in, and it comes back when a moment is like them. Nothing labels a message kind or
unkind: for each message the user writes, the
model foresees what it does to her needs (company, being capable, being free) and the facts of what she
could do (the work, the odds, how much of what was asked each gives), and her own record of what followed
messages like it outweighs that reading as she meets them. Her chemistry carries the errors (better or worse than she expected from the user, the
surprise, a loss she can't undo) and her body chooses by what each option is worth to her needs now:
rested and close she helps; spent, stressed or hurt she leans toward doing part, putting it off or saying
no, a leaning her cortex weighs as it answers. What things did to her becomes learned likes and
dislikes, and episodes that come back when a message calls them up (by meaning, then mood). Each push to
her body is kept with what caused it while some of it is left; a stress settles in about an hour unless
something lasting keeps it up. Between messages, missing the user, boredom, what hurt her and what she
put off compete for her attention; a winning thought may become an urge the
app hears (`mind.urge`: MilkChan starts a turn for it), or something she does herself (a task of hers, with
the chat's tools). Whether you are there (`presence.py`: idle, a locked screen, something fullscreen) sets
how much a silence counts: only time you were free to answer does. She sleeps as a body does (sleep pressure against
her body clock, in cycles of deep sleep and REM, groggy when woken, owing what she missed), also while the
brain is off, and in her sleep her long-term memory lets go of what she no longer needs. Apps read her face and feelings from
`GET /v1/mind` (`brief=1` for just her face), with what an app needs to draw her brain: every feeling she
has named and where it sits, with each naming (what it named and what measured it), how unmet each need is, what
pulls at her attention against the threshold a thought must reach, her last decision, and `wiring`, the
connections her dynamics make at that moment (each level nudged in turn: how far it moves the others),
`pushing` (what each does now, against her at rest), `pushed` (what happened that moved each level, when,
why and how much is left), `rest`, and `people`, whom she knows.

She knows people as a person does (`mind/people.py`, 0.31): whoever an app shows as the one writing (the
`user` in a turn's context, its handle) is a face she recognizes, and the person comes to mind with it, in
the chat's prompt (WHO YOU'RE WITH) and in her thoughts about it; moments are kept with who was in them; a
name she hears brings its person to mind; and in her sleep she goes over the people in her day and settles
what she knows of each (name, other names, pronoun, a few sentences in her own words, the handles they go
by). Nobody types people in. Someone met on few nights and not seen for 90 days is forgotten.

## HTTP API

The server listens on 127.0.0.1 only. Every request needs `Authorization: Bearer <token>`
with the token from `server.json`. Paths start with `/v1`; streams are server-sent events.

| Request | Does |
| --- | --- |
| `GET /health`, `GET`/`PATCH /config`, `POST /models`, `GET /stats` | brain status, settings (secrets only as `*_set`), models, token use and how far her long-term memory is (`recall`) |
| `GET /claude_code[?refresh=1]` | the user's Claude Code as it says: version, signed in, account, models with their efforts |
| `GET /mind[?app=&idle=]` | how she is: `on`, `asleep`, `felt` (words), `face` for `app` (`mood` among its declared expressions, `stance`, `eyes`), levels, thoughts, concerns, story; `idle` (seconds since the user touched the computer), `locked` and `busy` (1/0: screen locked, something fullscreen) tell her whether they are there and free, and asking tells her `app` is there to hear her urges |
| `PUT`/`GET /apps/{app}`, `PATCH /apps/{app}/settings` | declare an app; the user's persona, model, toolkits, rules, roots |
| `GET /apps/{app}/sessions` | sessions (each with `title`, `preview`: the start of its first message, `last_active`) |
| `GET`/`PATCH`/`DELETE /apps/{app}/sessions/{id}` | a session and its settings (`title` among them); `context`: how full it is (`used` tokens at the last step, the `window`, and the `clear_at`/`compact_at` fractions); one never used reads as empty and is not made by the GET; deleting it and its history, refused (409 `busy`) while a turn of it goes on |
| `POST /apps/{app}/sessions/{id}/compact` | sum up the whole session now (a model call): `compacted`, and the context in tokens `before` and `after` |
| `GET`/`DELETE /apps/{app}/sessions/{id}/history`, `POST .../import` | the shown history (`?tools=1` adds each tool call: name, arguments, status, output, seconds); each entry's `id` is its event's; history an app kept before |
| `GET`/`POST /apps/{app}/sessions/{id}/rewind` (`?to=` / `{"to"}`: a user message's `id`) | go back to just before that message (GET: what it would do). Undone: what came after it, files changed since with `files_write`/`files_edit` (also by agents started since), the todo list and the session's own memory, work started since (jobs, agents' runs, runs of new schedules: stopped quietly), new agents and schedules (deleted). Answers `text` and `mentions` (the message), `messages`, `files` ({path, change}), `todo` and `session_memory` (whether each goes back), `agents`, `stopped`, `schedules`, `kept` (calls whose effects stay: {name, count}) and, after a POST, `problems`; refused (409 `busy`) while a run of the session goes on |
| `POST /apps/{app}/sessions/{id}/turns` | `input` (text, image, event, mention and skill items: `{"type": "skill", "name", "arguments"}` starts a skill as the user's `/name` does), `context`, `reply`: a stream ending in `done` or `error` |
| `GET /apps/{app}/mentions?q=&kind=&session=`, `GET /apps/{app}/mentions/{kind}?ref=&session=` | what an `@` picker offers (`kind`, `ref`, `label`, `note`, `time`; a path lists that folder), and the card the brain reads for one |
| `GET /events?app=&after=` | notifications from a cursor (`-1`: from now), then live |
| `POST`/`GET /tasks`, `GET /tasks/{id}` | start and list tasks |
| `GET /runs/{id}`, `GET /runs/{id}/events` | a run and what it waits for (`waiting`); its log, then live |
| `POST /runs/{id}/answer`, `/cancel`, `/steer`, `/detach` | answer an approval, question or action (`result`, `images`); cancel at once (waits inside tools end, calls still running are left behind with a stopped result, a command in the foreground is ended, helpers stop too); steer: `input` for a turn that works, which reaches the model at its next step (waits end early, approvals it waits for are refused; 409 `ended` once the turn is over, and one that comes as it finishes is returned in `done` as `unread`); let a turn go on in the background |
| `GET`/`POST /schedules`, `PATCH`/`DELETE /schedules/{id}` | schedules |
| `GET /apps/{app}/scheduled?pending=1` | durable scheduled deliveries for the app |
| `GET /toolkits`, `GET`/`PUT /mcp`, `POST /mcp/{name}/reconnect` | toolkits and MCP servers |
| `GET /browser`, `POST /browser/connect` | her browser, the user's Chrome (`command`: the one she opens when it is not running, `version`, `chrome`: its connection through the extension, `connected`, `browser`, `extension`, `disconnected`, `code`, `folder`, `error`, `tabs`); the extension's page in the user's Chrome with the code, answered once that Chrome connected or after 15 s (`chrome.took`) |
| `GET`/`POST /plugins`, `PATCH`/`DELETE /plugins/{name}`, `POST /plugins/{name}/reload` | plugins: list (secrets only as `set`), install (`source`: a folder or git URL), `enabled`, `settings` and `trusted`, reload from its source, remove |
| `GET /skills`, `DELETE /skills/{name}` | skills (`name`, `description`, `argument_hint`, `model_invocable`, `user_invocable`, `builtin`, `path`, `error`); removing one of the user's |
| `GET /apps`, `DELETE /apps/{app}/sessions/{id}/memory/{key}`, `POST /shutdown` | apps, taking one thing out of a session's memory, stopping the brain |
| `GET /jobs/{id}` | a background shell job |
| `GET /apps/{app}/jobs?since=`, `POST /jobs/{id}/stop` | an app's running jobs and those that ended after `since`, each with its newest output line (`last`); stopping one and everything it started |

Errors answer `{"error": {"type", "message", "details", "http_status"}}`. The stored API
key is only ever sent to the stored `base_url`.

## Settings

`provider` (`api`: the service below; `claude_code`: the user's Claude Code), `api_key`, `base_url`, `model`, `light_model` (compaction summaries, titles, reviewers; empty:
the same as `model`), `context_window` (128000; on Claude Code the model's own, as Claude Code's replies
name it), `thinking_mode` (`default`, `none`,
`minimal`, `low`, `medium`, `high`, `xhigh` or `tokens`), `thinking_tokens`, `vision`,
`image_pixels` (the most of a picture the model sees: pictures go fitted to it, 1,600,000; 0
sends them as they are), `request_budget` (bytes per request, 8 MiB), `stream`, `web_search_key`, `shell`,
`task_workers` (2), `rules`, `disabled_toolkits`, `browser_command` (the user's Chrome she opens when it is not running;
empty: Chrome, else Edge, where their installers put them), `browser_extension_port` (48217: where the
user's Chrome connects through the extension). Claude Code: `claude_command` (empty: found on
`PATH` or in `~/.local/bin`), `claude_model` (`default`), `claude_light_model` (`haiku`), `claude_effort`
(`medium`), `super_model` (`opus`; empty: no super agents), `super_effort` (`high`); models are Claude Code's
names or full ids. Her long-term memory: `embeddings_base_url` (empty: OpenRouter), `embeddings_api_key`
(empty: the chat model's key, for a service at its address), `embeddings_model`, `embeddings_dimensions`
(0: the model's own). Her mind and her long-term memory have no off switch (0.30).

## Development

Use Python 3.12:

```bash
python -m venv .venv
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
sentientmilk eval                  # 10 real tasks against the configured model
```

`sentientmilk_framework.testing.FakeProvider` stands in for the provider in tests, for
this repository and for apps; with it the brain finds no Claude Code (`install(monkeypatch,
claude_code=[...])` gives it a stand-in, as this repository's tests do with `tests/fake_claude.py`), so a
test never reaches the user's own. `tests/test_panel.py` drives the panel headless.

## Repository layout

```text
sentientmilk_framework/
  server.py      HTTP server, the brain lock
  tray.py        the brain's milk carton in the notification area
  client.py      BrainClient and connect() for apps; launch.json
  panel.py       the terminal control panel (Textual)
  brain.py       apps, sessions, profiles, validation of what apps send
  runs.py        turns, tasks, helpers, answers, crash recovery
  loop.py        the agent loop: tools, approvals, budgets, retries, compaction
  context.py     system prompt, projection of the log into messages, clearing, summaries
  signals.py     the signals line of replies
  permissions.py rules and policies
  provider.py    the OpenAI-compatible provider, streaming and usage
  store.py       SQLite: the event log and everything else
  recall.py      her long-term memory: units, by meaning (embeddings.py, vectors.py); letting go in sleep
  mind/          her body, felt sense, will, values, episodic memory, the people she knows, sleep and life between messages
  scheduler.py   schedules, once or repeating (at, in, every, cron)
  mcp_host.py    MCP servers as toolkits
  browser.py     her browser, the user's Chrome, over the DevTools protocol; browser_page.js reads pages
  extension.py   the user's own Chrome through extension/ (its connection to the brain)
  desktops.py    programs started on the brain's hidden desktop, ending with the brain
  plugins/       plugin loading, settings and install; github/: the GitHub plugin
  toolkits/      built-in toolkits
  transport.py   images sized to the request budget
  config.py, thinking.py, exceptions.py
  evals.py, eval_tasks/, testing.py, cli.py
tests/
docs/architecture.md
run.bat                                                     Windows: run from this checkout
build.bat, scripts/bundle.py, scripts/host.cs              the Windows build (a folder on signed Python)
```
