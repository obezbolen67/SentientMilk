"""Browser: the user's own Chrome (browser.py), for the web as a person uses it: pages that need scripts, clicks,
forms, sign-ins, games. Pages come as text with an id on each thing she can use and a place on what shows without
words; she acts on ids or at points in page pixels, several steps per call, and is told what each act changed."""

from typing import Optional

from . import ToolContext, Toolkit, ToolResult, cap, tool

STEP = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["click", "fill", "type", "key", "hover", "scroll", "drag", "upload",
                                              "wait", "open", "back", "forward", "reload", "dialog", "auth", "save",
                                              "close", "show"]},  # browser.STEPS
        "target": {"type": "string", "description": "An id from the latest view (e5), a slot of a scene laid out "
                                                    "evenly (\"e18 r3c5\": its middle, empty or not), or a point "
                                                    "\"x,y\" in page pixels of the tab's window (as in its picture "
                                                    "and the view's boxes)."},
        "text": {"type": "string", "description": "fill: what the field holds after (an option's text for a "
                                                  "select, true/false for a checkbox); type: text to type; key: keys "
                                                  "(Enter, Tab, Escape, ctrl+a, shift+Tab, several with spaces); "
                                                  "scroll: down, up, top or bottom; wait: words to wait for (none, "
                                                  "with a target: until that part changes; neither: until the page "
                                                  "has loaded); "
                                                  "open: the address; dialog: a prompt's answer; auth: a username you "
                                                  "know; save: a file name in the working folder (.pdf, .png, .jpg, "
                                                  ".html, .mhtml)."},
        "secret": {"type": "string", "description": "fill, in place of text: the name of a value the user typed for "
                                                    "this field in browser_secrets. It goes into the field unseen; "
                                                    "each value types once. auth: the password the user typed for "
                                                    "Chrome's sign-in box."},
        "user": {"type": "string", "description": "auth: the name of the username the user typed for Chrome's sign-in "
                                                  "box (browser_secrets, target auth.username)."},
        "to": {"type": "string", "description": "drag: where it ends (an id, a slot \"e18 r3c5\" or \"x,y\")."},
        "files": {"type": "array", "items": {"type": "string"}, "description": "upload: the files' paths."},
        "amount": {"type": "number", "description": "scroll: screens (1 if not given); wait: seconds at most "
                                                    "(20 if not given)."},
        "accept": {"type": "boolean", "description": "dialog: true to accept (OK), false to dismiss (Cancel); auth: false "
                                                    "cancels Chrome's sign-in box."},
        "double": {"type": "boolean", "description": "click: a double click."},
        "button": {"type": "string", "enum": ["left", "right", "middle"]},
    },
    "required": ["action"],
}
TAB = "Which of your tabs (t1, t2...); empty: the one you are in."
GUIDE = ("Your browser is the user's own Chrome, signed in as they are there: you work in tabs of your own (a "
         "purple SentientMilk group), and their own tabs are never yours. When Chrome is not running, your call opens "
         "it. Use it for the web (pages that need scripts, clicks, forms, accounts, games) rather than the screen; "
         "web_fetch stays quicker for reading a public page once. A page comes as lines, and each thing you can use "
         "has an id: button e5 \"Sign in\" (frames of the page and of other sites too). What shows without words has "
         "a line too, named by what the page calls it (its picture's file, its classes): things side by side (a "
         "board, a grid, a map's markers, a row of icons) are a scene, each with its place, as in picture e12 "
         "\"wp.png\" .piece.wp.square-52 @478,450 64x64; a scene whose things stand evenly (a board, a grid) has "
         "slots, r1c1 at its top left as it shows: its line says so, each thing's line its slot (in r7c5), and a "
         "slot is a target, \"e18 r5c5\", its middle whether something stands there or not. A box's @x,y is its "
         "top left corner, on the edge of the slot beside it: point at a middle, or name the slot. Places are page pixels of the tab's window as it is now (from "
         "its top left; width x height): a picture of the tab (browser_view picture=true) has the same pixels, "
         "boxes=true gives every thing's place, and a script's getBoundingClientRect() measures the same. Act in "
         "browser_act, all the steps you know in one call (fill e3, fill e4, click e5): by ids, or at a point \"x,y\" "
         "in page pixels for what has no id (a square of a board, a spot on a canvas). Its reply says what changed: "
         "words, things that moved in a scene, and where the picture changed when no words did (picture=true adds a "
         "picture after the steps). browser_open and each step return once the page has loaded and stopped "
         "changing, so no wait step is needed after a click or an address: wait with text for words that come later "
         "(a message, a job finishing), or with a target for a part to change (an opponent's move, a progress bar). "
         "Steps go in order in one call: what you do and the wait for its answer can be one act. "
         "Clicks and keys go in steps, as the user's own: a click a script makes up is not a person's, and pages may "
         "ignore it; a script reads a page, and changing the page itself (its size, what takes the pointer) breaks "
         "what the user sees there. Ids hold while the page lives; after a page changes to another, use the ids of its new view. "
         "Your tabs (t1, t2...) are this "
         "conversation's and stay; links that open a new tab or window open one of yours. Sign-ins (unless the user "
         "gave you what to type), checks that you are a human (never try to pass them yourself) and payments are "
         "the user's: the step show puts your tab in front of them for it. What you must not see (a card number, a "
         "password, a code) the user types in a panel: browser_secrets, then fill steps with secret. Before they "
         "pay for an order you put together, browser_review shows it to them as the page says it, for their yes; "
         "you never press pay (your browser refuses).")


def _seen(brain, run, arguments):
    return brain.browser.seen(run, arguments)


@tool(policy="auto", rule_arg="site", seen=_seen, guide=GUIDE, args={
    "url": "The address to open (https://...).",
    "new_tab": "Open it in a new tab of yours (keeping the page you are on); otherwise in the tab you are in."})
def browser_open(ctx: ToolContext, url: str, new_tab: bool = False):
    """Open a page in your browser and see it once it has loaded: its text, with an id on each thing you can use
    (links, buttons, fields), to act on with browser_act."""
    return cap(ctx, ctx.brain.browser.open(ctx, url, new_tab), "page")


@tool(readonly=True, rule_arg="site", seen=_seen, args={  # open and act show the page: this is for looking again
    "tab": TAB,
    "find": "Only the lines with these words (and what they are in): to find a field or a button on a long page.",
    "part": "An id (e12) of a part of the page, to see all of it: a long list or table shows only its start.",
    "picture": "Add a picture of the tab's window, in page pixels: for what words do not show (a canvas, a map, "
               "a layout, colours).",
    "boxes": "true: each thing with an id says where it is in the window now (@x,y width x height, page pixels): to "
             "work out places on a board, a map, a layout.",
    "texts": "true: every piece of text gets an id too (8,39 zł ⟨e44⟩): to point at names, prices and an address "
             "in browser_review."})
def browser_view(ctx: ToolContext, tab: str = "", find: str = "", part: str = "", picture: bool = False,
                 texts: bool = False, boxes: bool = False):
    """See a tab as it is now: its text, with an id on each thing you can use and a place on what shows without
    words."""
    result = ctx.brain.browser.view(ctx, tab, find, part, picture, texts, boxes)
    return ToolResult(cap(ctx, result.text, "page"), result.images)


@tool(policy="ask", rule_arg="site", seen=_seen, args={
    "steps": {"type": "array", "items": STEP, "description":
              "The steps in order, e.g. [{\"action\": \"fill\", \"target\": \"e3\", \"text\": \"milk\"}, "
              "{\"action\": \"click\", \"target\": \"e4\"}]. They stop at the first that fails, at a dialog of the "
              "page or Chrome's sign-in box, and when the tab goes to another site. Each waits for the page to load "
              "and settle. auth: answers Chrome's own sign-in box (a site's or a proxy's HTTP auth, outside the page): "
              "the username and password the user typed for it in browser_secrets, or accept false to cancel it. "
              "show: your tab in front of the user (they sign in or pass a check there, Chrome's sign-in box too); "
              "save: the page as a file; close: closes the tab."},
    "tab": TAB,
    "picture": "true: a picture of the tab's window after the steps (a board, a canvas, a game)."})
def browser_act(ctx: ToolContext, steps: list, tab: str = "", picture: bool = False):
    """Use a page as the user would: click, fill fields, type, press keys, scroll, drag, upload files, answer
    the page's dialogs and Chrome's sign-in box, go back, wait for a part to change. Says how each step went and what
    changed on the page once it settled: its words, things that moved, where its picture changed."""
    result = ctx.brain.browser.act(ctx, steps, tab, picture)
    text = cap(ctx, result.text, "page")
    return ToolResult(text, result.images) if result.images else text


@tool(readonly=True, rule_arg="site", seen=_seen, args={
    "tab": TAB, "offset": "Character to start from, to read further into a long page."})
def browser_read(ctx: ToolContext, tab: str = "", offset: int = 0):
    """Read a tab's page as text to read (an article, documentation, results), with its links: no ids, 20,000
    characters at a time."""
    return ctx.brain.browser.read(ctx, tab, offset)


@tool(policy="ask", rule_arg="site", seen=_seen, args={
    "code": "JavaScript run in the page (await works, and a return at its top): the value of its last "
            "expression, or what it returns, comes back as JSON.",
    "tab": TAB})
def browser_script(ctx: ToolContext, code: str, tab: str = ""):
    """Run JavaScript in a tab's page, with the page's own variables: to take data out of a page in bulk (every
    row of a table), or what its scripts keep. Clicks and keys go in browser_act's steps: pages may ignore a
    click a script makes up."""
    return cap(ctx, ctx.brain.browser.script(ctx, code, tab), "script")


@tool(readonly=True, rule_arg="site", seen=_seen, args={
    "kind": {"type": "string", "enum": ["console", "network"], "description":
             "console: what the page said (its logs, warnings and errors, the uncaught ones too); network: the "
             "requests it made, each with its status."},
    "tab": TAB, "find": "Only the lines with these words."})
def browser_log(ctx: ToolContext, kind: str = "console", tab: str = "", find: str = ""):
    """A tab's console or network requests since its page loaded: for why a page does not work, or what it
    asks its server for."""
    return cap(ctx, ctx.brain.browser.log(ctx, kind, tab, find), "page")


FIELD = {"type": "object", "properties": {
    "name": {"type": "string", "description": "What it is, in letters, digits and _ (card_number, password): the "
                                              "name a fill step types it by."},
    "target": {"type": "string", "description": "The field's id in the latest view (e14): where it goes, and nowhere "
                                                "else. Chrome's own sign-in box (outside the page): auth.username or "
                                                "auth.password."},
    "purpose": {"type": "string", "description": "What it is for, in a few words the user reads beside it (\"your "
                                                 "card number, to pay for the order\")."}},
    "required": ["name", "target", "purpose"]}


@tool(policy="auto", rule_arg="site", seen=_seen, args={
    "fields": {"type": "array", "items": FIELD, "description": "The fields the user types into, one each."},
    "tab": TAB})
def browser_secrets(ctx: ToolContext, fields: list, tab: str = ""):
    """Ask the user to type what you must never see (a card number, a password, a one-time code) in a panel in their
    chat: it shows them the site and the field each goes into, and waits until they typed it or closed the panel.
    What they type stays out of your sight: a fill step with secret types it into its field."""
    return ctx.brain.browser.ask_secrets(ctx, fields, tab)


PART = ("Its id in the latest view (e44; browser_view texts=true gives each piece of text one): the brain reads it "
        "from the page, so the user sees what the page says.")
LINE = {"type": "object", "properties": {
    "name": {"type": "string", "description": "The item's name. " + PART},
    "size": {"type": "string", "description": "Its size or weight, if the page shows one. " + PART},
    "quantity": {"type": "string", "description": "How many. " + PART},
    "price": {"type": "string", "description": "Its price for one. " + PART},
    "total": {"type": "string", "description": "The line's total. " + PART},
    "why": {"type": "string", "description": "In one line, why this one, when you chose between options (a variant, "
                                             "a size, a pack, how many; cheapest per kg or per pack): the user checks "
                                             "the rule you used."}},
    "required": ["name", "total"]}
CHARGE = {"type": "object", "properties": {
    "label": {"type": "string", "description": "What it is, in your word: Delivery, Packing, Service."},
    "amount": {"type": "string", "description": "What it costs. " + PART}}, "required": ["label", "amount"]}


@tool(policy="auto", rule_arg="site", seen=_seen, args={
    "lines": {"type": "array", "items": LINE, "description": "Each item of the order, as the page lists it."},
    "charges": {"type": "array", "items": CHARGE, "description": "Every charge besides the items: delivery, "
                                                                 "packing, service fees."},
    "total": "What the order costs in all. " + PART,
    "shortfall": "What is missing to a minimum order or to free delivery (\"12,00 zł to free delivery\"), if the "
                 "page says it. " + PART,
    "slot": "The delivery or pick-up time. " + PART,
    "address": "Where it goes. " + PART,
    "unverified": "What you could not check, in plain words (a substitution policy, a price that only shows at "
                  "payment): the user reads it last.",
    "tab": TAB})
def browser_review(ctx: ToolContext, lines: list, total: str, charges: Optional[list] = None, shortfall: str = "",
                   slot: str = "", address: str = "", unverified: str = "", tab: str = ""):
    """Before anything is paid for an order you put together (a basket, a booking, a form you filled), show it to
    the user in a panel in their chat as the page says it, from the page with its pay button: you point at the
    page's parts, the brain reads each from the page with a picture of it, and your why beside each choice. Waits
    for their yes or no; a yes is for exactly what they saw (an order that changes asks again). After a yes you may
    press its pay (place order, zapłać...) in this turn, while the page still shows that order; without one your
    browser refuses to. If the page with the pay button does not say what is ordered or the total, they cannot
    approve it here: get the order ready, show them the tab (browser_act, the step show) and leave the last press to
    them."""
    order = {"lines": lines, "charges": charges or [], "total": total, "shortfall": shortfall, "slot": slot,
             "address": address, "unverified": unverified}
    return ctx.brain.browser.review(ctx, order, tab)


TOOLKIT = Toolkit("browser", "The user's own Chrome, signed in as they are: open sites, read them, click, type, fill "
                             "in forms, in tabs of your own there.",
                  [browser_open, browser_view, browser_act, browser_read, browser_script, browser_log, browser_secrets,
                   browser_review])
