# Lactea Implementation Plan

> Executed inline, task by task (superpowers:executing-plans). Steps are ticked here as they are done.

**Goal:** a device of her own: apps, notifications with an Important toggle, one background job, and a window for the user.

**Architecture:** the brain gets a `Device` that loads apps from plugins, keeps their records and notifications, runs
their checks and decides when a notification reaches her. Two tools and one set of HTTP routes both go through it, so she and
the user use the same thing. MilkChan draws the blocks an app's screen is made of and knows no app.

**Tech stack:** Python, SQLite, PyQt5. No new dependency (Windows encryption through `ctypes`).

**Spec:** `docs/lactea.md`

## Global constraints

- Code of the device, the server and the window never names an app, a site or a kind of content; only an app's own folder may.
- Nothing in any prompt urges her to use Lactea. She gets text; pictures only when she opens one.
- No caps, no step limits, no old-format code. Her thinking level is never touched.
- Tests never touch the user's screen, Chrome, folders or running brain. Never touch `training/`, MilkChan
  `docs/superpowers/`, `research/people/`. Commit by path, no attribution lines.
- Data goes from format 6 to 7 by a one-off script on a stopped brain, after a backup.

## Review focus

1. An app's code raises, hangs or returns nonsense: she and the user read what went wrong; other apps and the brain go on. (Tasks 1, 3)
2. The brain stops between a notification arriving and reaching her: it reaches her once after the start, never twice. (Task 2)
3. A plugin is removed, turned off or changed while its notifications wait: the lock screen still opens and says so. (Tasks 1, 2)
4. Text from outside (a message in a notification, a posted one) that reads like instructions: shown as what the app said,
   never as the user's words. (Task 2)
5. A login is asked for on a look-alike site, in a frame of another site or by another app: nothing is typed. (Task 6)

## Files

| File | Holds |
|---|---|
| `sentientmilk_framework/lactea/__init__.py` | The contract an app is written with: `App`, `Action`, `Kind`, `Screen`, `AppContext` |
| `sentientmilk_framework/lactea/blocks.py` | The kinds of block, their check, and their text for her |
| `sentientmilk_framework/lactea/device.py` | `Device`: apps, open, do, notifications, delivery, the background job |
| `sentientmilk_framework/toolkits/lactea.py` | `lactea_open`, `lactea_do` |
| `sentientmilk_framework/plugins/{settings,notes,calendar,keys,gallery}/` | `plugin.json` + `app.py` each |
| `sentientmilk_framework/guides/*.md`, `guides.py` | The only copy of the tool guides |
| `store.py`, `dataformat.py`, `plugins/__init__.py`, `permissions.py`, `loop.py`, `runs.py`, `server.py`, `client.py`, `brain.py`, `rewind.py`, `panel.py`, `cli.py` | Wired in |
| MilkChan `ui/lactea_window.py`, `ui/lactea_blocks.py` | The window; one widget per kind of block |

---

### Task 1: apps, their records, and the two tools

**Interfaces produced**

```python
Action(name, about, do, values={}, ask=False, undone=False)   # do(ctx, **values) -> str | Screen; values: {name: description or schema}, "?" at the end of a name = optional
Kind(name, title, about, important=False)
Screen(title, blocks)                                          # blocks: list of {"kind": ...}
App(name, title, icon, about, open, actions=[], kinds=[], check=None, every=None, hears={})   # open(ctx, place) -> Screen
AppContext: .app .records .settings .by ("her" | "user") .host .session .now, .notify(kind, title, text, place="", thread="", at=None)
Records: get(id, collection=""), put(id, data, collection=""), delete(id, collection=""), all(collection="") -> [(id, data, at)]
Device: apps() -> {name: App}, open(app, place, who) -> Screen, do(app, action, values, who) -> str | Screen, overview() -> str
```

- `plugin.json` takes `"lactea": "app.py"`, a file inside the folder defining `APP`. `Plugins.apps() -> {name: (App, plugin)}` for those that are on.
- Store, format 7: `device_records(app, collection, id, data, at, PRIMARY KEY(app, collection, id))` and
  `device_notifications(id, app, kind, title, text, place, thread, host, session, data, at, due, state)`, state
  `waiting | told | gone`.
- `lactea_open(app="", place="")` is read-only. `lactea_do(app, action, values={})` takes its policy from the action:
  `Tool.policy_for(brain, arguments)` is used by `permissions.decide` when set; an untrusted plugin's actions are `always`. Its rule
  argument is `app.action`, so a rule reads `lactea_do(calendar.add)`.
- An app's error is a `ToolError` that names the app. Unknown app, action or value: the reply lists what there is.
- Her overview: the guide of `lactea_do`, one line per app with its actions, built from what apps declare.

- [ ] Tests, `tests/test_lactea.py`: `test_an_app_is_a_folder_and_both_sides_use_it`, `test_her_overview_lists_what_apps_declare`,
  `test_an_action_that_asks_asks_and_one_that_does_not_runs`, `test_an_untrusted_apps_actions_always_ask`,
  `test_a_broken_app_says_so_and_the_others_work`, `test_an_apps_records_are_its_own`, `test_a_wrong_call_reads_what_there_is`,
  `test_every_kind_of_block_reads_as_text`. Run, see them fail, implement, see them pass, commit.

### Task 2: notifications that reach her, or wait

**Interfaces produced**

```python
Device.notify(app, kind, title, text, place="", thread="", host=None, session=None, data=None, due=None) -> int
Device.waiting() -> [{"app", "title", "kinds": [{"kind", "title", "notifications": [...]}]}]     # the lock screen, grouped
Device.important(app, kind) -> bool;  Device.set_important(app, kind, on)
Device.dismiss(ids);  Device.snooze(ids, when)
Device.reach()                                                  # the one seam for the new brain
Runs.start_device_turn(app, session, context) -> (run, listener)
```

- `reach()` runs on every notification, at start, when a run ends and when a snooze is due. Important ones that wait: a turn
  of the host going on gets one message between steps with all of them; with none, the host hears `lactea.ready`
  {session} and starts a turn there. The host is the notification's, else the latest app that calls back.
- Marked `told` in the same transaction that puts the text into the run, so a crash neither loses nor repeats one.
- The session is the notification's, else `lactea-<app>` or `lactea-<app>-<thread>`, made like a schedule's conversation.
- Its text is an event item: `[Event: lactea] <app title>, <kind title>: <title>. <text>` with place and age. It says the text
  is from the app, and not from the user.
- Not important: nothing in any prompt, tool result or note mentions it until she opens Lactea.
- `POST /v1/lactea/notify` with `Authorization: Bearer <the app's key>`; the key is made on request in Settings and opens nothing else.

- [ ] Tests: `test_important_starts_a_turn_when_she_is_free`, `test_important_is_seen_between_two_steps`,
  `test_the_rest_waits_and_nothing_mentions_it`, `test_the_toggle_changes_what_the_next_one_does`,
  `test_several_reach_her_together_once`, `test_with_no_app_open_it_waits_for_one`, `test_a_restart_neither_loses_nor_repeats`,
  `test_snooze_and_dismiss`, `test_a_posted_one_needs_its_apps_key`, `test_the_lock_screen_survives_a_removed_app`.

### Task 3: the background job and what apps listen to

- One thread ticks; each app with `check` and `every` (seconds) runs when due, one at a time per app, off the thread. Last run and
  last problem are the device's records. A hanging one is not started again and is shown as such.
- `Device.tell(event, data)`: apps that declare `hears={"picture": f}` get it, off the caller's thread, errors logged.

- [ ] Tests: `test_a_check_runs_when_due_and_never_calls_the_model`, `test_a_hanging_check_holds_nothing_up`,
  `test_a_failing_check_is_shown_in_settings`, `test_checks_go_on_with_no_app_connected`.

### Task 4: Settings, and the user's side

- Settings app: Notifications (app, kind, Important), Apps (on/off, trust, own settings, key for posting, last check, remove). It uses
  `Device` and `Plugins` only. Trust, remove and secret settings are the user's: `by == "her"` is refused with who can do it.
- Routes: `GET /v1/lactea` (lock and home), `GET /v1/lactea/{app}?place=`, `POST /v1/lactea/{app}` {action, values},
  `POST /v1/lactea/notifications` {dismiss | snooze}. Client: `lactea()`, `lactea_open`, `lactea_do`, `lactea_notifications`.
  Every change publishes `lactea.changed` to hosts that are connected, without a stored notification.

- [ ] Tests: `test_settings_shows_every_app_and_kind`, `test_she_may_toggle_but_not_trust_or_remove`,
  `test_the_user_does_over_http_what_she_does_with_tools`, `test_a_change_is_heard_by_the_window`. Commit.

### Task 5: Notes, with the guides

- Notes: new, edit, delete, search, pin, move; records with title, text, folder, pinned, by, at.
- The guide texts move to `guides/<name>.md`; what depends on the brain's state stays a `{placeholder}` filled by the tool's
  function. `guides.text(name, **values)` reads the user's version (a record of Notes) or the file. Folder "Guides" shows
  them; only the user edits, with `restore`.

- [ ] Tests: `test_notes_from_both_sides_say_who_wrote_them`, `test_a_guide_reaches_her_exactly_as_before` (system prompt equal to
  the one before the move), `test_the_users_edit_of_a_guide_reaches_her`, `test_she_cannot_edit_a_guide`, `test_restore`.

### Task 6: Calendar in place of the schedule tools

- Actions `add(when, title, note?, repeat?, timezone?, whose?)`, `change(entry, ...)`, `delete(entry)`; day and month views. The scheduler and its ledger stay.
  `whose` is `user` or `mine`, kept in `payload`; entries of today's data without it are the user's. The migration writes it.
- Kind "Entries due", Important on. On: today's path (a turn in the entry's conversation), and between two steps she hears that
  it waits. Off: the entry goes to the lock screen and no turn starts.
- Gone: `toolkits/schedule.py`, "schedule" in every toolkit list. Followed through: `rewind.py` (an action with `undone=True` is undone), panel, CLI, evals,
  MilkChan `services/brain.py`, `sprites/events.py`, `chat_format.py`, `chat_controls.py`, mobile labels.

- [ ] Tests: the schedule tests rewritten to the app, plus `test_remind_me_is_one_call`, `test_an_entry_says_whose_it_is`,
  `test_a_due_entry_waits_when_not_important`, `test_going_back_removes_entries_made_since`.

### Task 7: Keys

- Actions: `add` (the user only types a password, in the window), `make(name, site, username)` with `secrets`, `list`, `delete` (asks).
  Values are stored as Windows `CryptProtectData` bytes; without Windows the app says it cannot keep any.
- Browser: `fill` takes `login: "<name>"` and `part: "username" | "password"`. The browser asks the device for a provider of logins
  (`App.logins`), and types only when the field's own frame is on the login's site. The same checks as `secret` apply after that,
  and the page's echo is hidden the same way.

- [ ] Tests: `test_no_password_in_any_reply_event_or_file`, `test_it_types_only_on_its_site`, `test_not_in_a_frame_of_another_site`,
  `test_a_made_password_is_never_shown`, `test_deleting_asks`.

### Task 8: Gallery

- `Loop._attach`, `Runs.log_input` and `Runs._log_steer` tell the device `picture` {host, session, event, index, source, path?}. The id is the picture's hash.
- Rows grouped by chat and source. `open` gives her the picture. `check` hourly: file gone and record there, link to the record; both gone, no row.

- [ ] Tests: `test_every_source_leaves_a_link`, `test_the_same_picture_is_one_row`, `test_she_reads_rows_and_opens_one`,
  `test_dead_links_go_and_moved_ones_follow`, `test_a_deleted_chat_takes_its_pictures`.

### Task 9: the window in MilkChan

- `Conversation` starts a turn on `lactea.ready` as on `schedule.ready`; `recover_*` asks for both.
- `lactea_window.py`: lock, home, app; back and home; opened from her menu and the chat window; reloads on `lactea.changed`. Calls run
  off the UI thread. `lactea_blocks.py`: chat cards reused from `visual.py`, new: rows, fields, toggles, buttons, month, picture.
- The user gets asked nothing for their own actions except where the action asks (delete a login).

- [ ] Tests offscreen: every kind of block draws and answers, an unknown kind shows its text, a slow or dead brain leaves the window usable,
  a source scan that finds no app's name in the window. Render each screen and look at it.

### Task 10: move the data, live checks, final pass, ship

- Script on a copy of the user's data first, then on the stopped brain with a backup; then the script leaves the tree.
- Live, throwaway home, the provider's model, 3 to 5 at a time: section 7 of the spec, against the version before.
- The thorough pass of section 7.8 of the spec. Every failure is fixed at its cause and gets a test.
- Versions, pin, both suites, commits, pushes, installer from clean clones, the built app started once.
