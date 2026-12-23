# Lactea: design

Date: 2026-12-23. Status: **waiting for the user's approval**. Nothing is built yet.
Covers SentientMilk (the device itself) and MilkChan (the window that shows it).

"My call" marks a choice nobody asked for, which can be changed.

## 1. What it is for

Lactea is a device of her own, as a phone is for a person: apps, a calendar, notes, and notifications that reach
her. She will have wants of her own once her new brain is in; Lactea is what she can organise them with. It is built
now, so that it is ready for that brain, and it already works with the language model alone.

**Works when**
- she can plan something, is reached at its time by a line she wrote herself, and does it, moves it or lets it go;
- an app can notify her, and one toggle decides whether that reaches her at once or waits until she looks;
- a new app is a folder: neither the device nor the window has code that knows its name;
- the user sees and uses the same device she does.

**Never**
- Nothing tells her to use it. It is described as something she has, not something she should do.
- No list of sites, apps or words in the code of the device.

**Not in this version:** private notes, Lactea in the Android app, an Instagram app (section 5 is what it will plug into),
deciding by herself in free time (the new brain's job).

## 2. Approaches

| | For | Against |
|---|---|---|
| A toolkit for each app | Simple | Her tool list grows with every app |
| **One device that opens any app (picked by the user)** | A new app adds no tools; both see one screen | A little more to build |
| An Android emulator | Real apps | Heavy, slow, fragile |

## 3. How she uses it

Two tools, whatever is installed:

- `lactea_open(app, place)`: look. No app: the lock screen (what waits) and the home screen (her apps).
- `lactea_do(app, action, values)`: do something in an app. It needs no `lactea_open` first.

Her tool overview lists each app with its actions and their values, written from what the apps declare:
`calendar: add(when, title, note?, repeat?), move(entry, when), ...`. So "remind me at five" stays one call, as today.

## 4. Apps

An app is a plugin folder whose `plugin.json` names it: `"lactea": "app.py"`. Installing, trusting, settings and
updates are what plugins have already. She can write one herself; the user approves every install, because its code
runs on their computer. The apps below are made the same way, so the contract is proven by its first users.

An app declares, as data:

- its **name, icon and one line** about it;
- its **actions**, with their values and whether they ask the user first;
- its **screens**: blocks from a fixed set of kinds. She reads them as text, the window draws them. Most kinds are the
  cards the chat draws already; new ones are rows that open something, fields to fill, toggles, buttons and a month;
- its **kinds of notification** (section 5);
- optionally a **check** that runs every so often in the background.

Each app gets its own storage, which other apps cannot see.

| App | What it does |
|---|---|
| **Calendar** | Entries, once or repeating, each with a title and her own note. Day and month view. |
| **Notes** | New, edit, delete, search, pin, folders. The user and she share them; each note says who wrote it. |
| **Keys** | Logins. See below. |
| **Settings** | Notifications (every app, its kinds, the Important toggle) and Apps (on or off, trust, the app's own settings, remove). |

**Calendar replaces the schedule tools.** The scheduler underneath stays, so existing schedules simply appear there. An
entry remembers whose it is. One the user asked for is a promise and says so when it rings; one of her own is hers to
do, move or drop.

**Notes hold the tool guides.** The texts that explain her tools become ready-made notes in a folder "Guides", and are the
only copy. Each still comes to her with its tool, so she need not look it up. Only the user edits a guide, with a button
to restore the original (my call: she could otherwise break her own tools); beside it she writes notes of her own.

**Keys (my call, accepted).** Encrypted with the Windows account. She sees names and sites, never the password. In the
browser she fills one by name, and only on the site it belongs to. For a new account she can have one made, so
no password has to appear in a chat.

## 5. Notifications

A notification has an app, a **kind**, a title, a text, where it leads, and optionally a thread (one conversation, one
calendar entry). They are grouped by app, then by kind.

**Where they come from.** One entry, `notify(...)`, with three ways in:
1. the app's own code, for example when a calendar entry is due;
2. the app's background check, for example looking for new messages every few minutes;
3. an address on this computer that another program can post to, with a key for each app.

An Instagram app would declare kinds such as "Direct messages", "Comments" and "Likes" and use the second way. The device
only ever sees "an app has a notification of a kind".

**Important.** Every kind has this toggle. The app suggests how it starts; the user and she can both change it in Settings.

| | Important on | Important off |
|---|---|---|
| She is free | It reaches her now, in a conversation of that app or thread | It waits on the lock screen |
| She is working | She sees it between two steps, and may leave it for later | It waits on the lock screen |
| MilkChan is closed | It reaches her once she is back | It waits on the lock screen |

- What waits is not mentioned to her anywhere: she finds it when she opens Lactea, as on a real lock screen.
- Several that arrive before she gets to them reach her together, once.
- Reached by one, she can open it, act, snooze it, dismiss it, or do nothing.
- Permissions do not change. If what she then does needs the user's yes and they are away, it waits for them.

**For the new brain.** "This important notification reaches her" is one function. Today it starts a turn; later the brain
takes it over and decides what it is worth. Nothing else has to change.

## 6. The window

MilkChan shows Lactea in a window of its own in its pixel look, opened from her menu and the chat window: lock screen, home
screen with icons and counts, and the apps. The user can do there whatever she can. While it is open it follows what
she does. The window knows kinds of blocks, never apps, so an app she writes has a screen at once.

## 7. Order, and how it is checked

1. The device: apps, storage, notifications, Settings.
2. Notes with the guides. 3. Calendar in place of the schedule tools. 4. Keys. 5. The window.
6. Live checks with her real model, in a throwaway home: "remind me" still takes one call; her tool use is no worse
   with the guides as notes; an important notification reaches her and another waits; she writes a small app and it works.

The database gets new tables, so the user's data moves to the new format once, with a backup made first.

**Risks.** A site may close automated accounts (Instagram restricts them). Notes and notifications she reads go to the model
provider, as chats do. An app's code has the user's rights, which is why installs always ask.
