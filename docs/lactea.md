# Lactea: design

Date: 2026-12-23. Status: **built** (SentientMilk 0.60, MilkChan 1.6; the phone 0.61, 1.7), the user's go-ahead 2026-12-23.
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

**Text for her, pictures for the user.** Everything she gets from Lactea is short text or a tool's answer: no screenshot of
it, nothing to look at or click through. The window is the user's view of the same data. She gets a picture only when
the picture is the thing itself, such as one she opens in the Gallery.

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
- optionally a **check** that runs every so often in the background (below);
- optionally what it **listens to** on the device, such as "she received a picture";
- optionally the **logins** it keeps, for her browser to type.

Each app gets its own storage, which other apps cannot see.

**The background job.** The device has one job that ticks and runs each app's check when it is due, as often as the app
asked. It is plain code: it never starts the model, and she is not told that it ran. It goes on while MilkChan is closed,
as SentientMilk does. A check that fails or hangs does not hold up the others; Settings shows the user which one and why.
Only a check that calls `notify(...)` can lead to anything she hears of.

| App | What it does |
|---|---|
| **Calendar** | Entries, once or repeating, each with a title and her own note. Day and month view. |
| **Notes** | New, edit, delete, search, pin, folders. The user and she share them; each note says who wrote it. |
| **Keys** | Logins. See below. |
| **Gallery** | Links to every picture she received. See below. |
| **Settings** | Notifications (every app, its kinds, the Important toggle) and Apps (on or off, trust, the app's own settings, remove). |

**Calendar replaces the schedule tools.** The scheduler underneath stays, so existing schedules simply appear there. An
entry remembers whose it is. One the user asked for is a promise and says so when it rings; one of her own is hers to
do, move or drop. An entry has a conversation of its own, so an important one starts there at its time even when she works in
another chat, as before.

**Notes hold the tool guides.** The texts that explain her tools become ready-made notes in a folder "Guides", and are the
only copy. Each still comes to her with its tool, so she need not look it up. Only the user edits a guide, with a button
to restore the original (my call: she could otherwise break her own tools); beside it she writes notes of her own.

**Keys (my call, accepted).** Encrypted with the Windows account. She sees names, sites and usernames, never the password;
the user can read it in the window. In the
browser she fills one by name, and only on the site it belongs to. For a new account she can have one made, so
no password has to appear in a chat.

**Gallery.** Every picture she receives in a session gets a link there by itself: from the user, a tool, the screen, a web
page. All of them already pass through two places in SentientMilk (a message's input and a tool's pictures), so nothing has
to be added per source.
- A link leads to the file when the picture came from one, otherwise to the chat's record, which keeps it already. No
  copy is made, so deleting a chat deletes its pictures too.
- She sees rows of text: when, from where, which chat, the link. Opening one shows her the picture. The user sees thumbnails.
- The same picture seen again is one row. Rows are grouped by chat and source, so forty looks at the screen are one row
  that opens (my call).
- Its background check follows the links. If the file is gone but the chat still has the picture, the link moves to the
  chat; if both are gone, the row goes (my call).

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

- A notification leaves the home screen once she opened what it leads to, or a screen that lists it. The others wait on.
- What waits is not mentioned to her anywhere: she finds it when she opens Lactea, as on a real lock screen.
- Several that arrive before she gets to them reach her together, once.
- Reached by one, she can open it, act, snooze it, dismiss it, or do nothing.
- Permissions do not change. If what she then does needs the user's yes and they are away, it waits for them.

**For the new brain.** "This important notification reaches her" is one function. Today it starts a turn; later the brain
takes it over and decides what it is worth. Nothing else has to change.

## 6. The window

A phone on the desktop, in MilkChan's pixel look (1.7): a body one moves it by, a power key, a lock screen, a home screen
with coloured icons, notifications pulled down from the top or dropping in, the open apps side by side. The wallpaper is the
Milky Way over a district of panel flats, at the hour it is. The mouse is a finger: lists are dragged and run on, a card is
pushed aside, a month or a picture is turned with a swipe, a swipe from the left edge is back. Every gesture has a press and
a key that do the same, and with Windows' animation effects off nothing moves.

An app stays open as it was left. A sheet one writes on (a note) is saved as one leaves it; a form with something typed is
asked about; what takes something away asks first. It reads again when something changed, so it shows what she does. The
window knows kinds of blocks, never apps, so an app she writes has a screen at once.

The user's screens and hers differ where a phone and a text do (`ctx.by`): the user gets a month with the chosen day's plan,
"Tomorrow, 17:00", a page to write on, albums; she gets the same data in as few words as before. What only says how a block
is drawn (icon, grid, look, tone, earlier, later) is not in her text.

In MilkChan: lactea_window.py (the phone), lactea_app.py (an open app and its trail of screens), lactea_blocks.py (the kinds),
lactea_phone.py (what they are drawn with), lactea_touch.py (the finger).

## 7. Order, and how it is checked

1. The device: apps, storage, notifications, the background job, Settings.
2. Notes with the guides. 3. Calendar in place of the schedule tools. 4. Keys. 5. Gallery. 6. The window.
7. Live checks with her real model, in a throwaway home: "remind me" still takes one call; her tool use is no worse
   with the guides as notes; an important notification reaches her and another waits;
   she finds an earlier picture in the Gallery; she writes a small app and it works.
8. A thorough pass over all of it at the end (the user's request): every action of every app by her and by the user in the
   window, both states of Important in all three situations, restarts in the middle, broken and hanging apps, the move of
   a copy of the user's data, every screen rendered and looked at, both full test suites, and the installed build started.

The database only gets new tables, so the user's data stays as it is (checked on a copy), and the format with it.

**Risks.** A site may close automated accounts (Instagram restricts them). Notes and notifications she reads go to the model
provider, as chats do. An app's code has the user's rights, which is why installs always ask.
