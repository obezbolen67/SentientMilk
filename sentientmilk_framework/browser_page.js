// Her view of a page and what acting on it needs. It runs in the brain's own isolated world of the page
// (Page.createIsolatedWorld): the page's scripts cannot see it, and it sees the page's DOM as it is.
// browser.py evaluates this function once per document with the first id to give out, then calls __milk.
(function install(base) {
  if (globalThis.__milk) return globalThis.__milk.next();
  let next = base, menus = true;
  const ids = new WeakMap(), byId = new Map();
  // frames of another site run in processes of their own, read in worlds of their own: browser.py gives each
  // frame's iframe element here its key, and a view says where that frame's own view goes
  const marks = new WeakMap(), marked = new Map();
  // fields filled with what the user typed for her (browser_secrets): what they hold never shows in a view
  const secrets = new WeakMap();
  let holds = false;  // some field here has one
  addEventListener('contextmenu', e => { if (!menus) e.preventDefault(); });  // her right clicks: the page's menu only
  let lastChange = performance.now();
  let sight = null, sightRoot = null;  // the debug view "see what she sees": what she was given, drawn over the page for the user
  const ours = m => m.target === sight || (m.type === 'childList' &&
    [...m.addedNodes, ...m.removedNodes].every(node => node === sight));
  const observer = new MutationObserver(list => { if (!list.every(ours)) lastChange = performance.now(); });
  const watched = new WeakSet();
  function watch(doc) {
    if (watched.has(doc)) return;
    watched.add(doc);
    observer.observe(doc, {subtree: true, childList: true, attributes: true, characterData: true});
  }
  watch(document);

  const ACTIVE_ROLES = new Set(['button', 'link', 'checkbox', 'radio', 'tab', 'menuitem', 'menuitemcheckbox',
    'menuitemradio', 'option', 'switch', 'combobox', 'textbox', 'searchbox', 'slider', 'spinbutton', 'treeitem']);
  const GROUP_ROLES = {dialog: 'dialog', alertdialog: 'dialog', navigation: 'nav', main: 'main', banner: 'header',
    contentinfo: 'footer', complementary: 'aside', form: 'form', search: 'search', menu: 'menu', menubar: 'menu',
    listbox: 'listbox', tablist: 'tabs', tree: 'tree', grid: 'table', table: 'table', radiogroup: 'group',
    toolbar: 'toolbar'};
  const GROUP_TAGS = {dialog: 'dialog', form: 'form', nav: 'nav', main: 'main', header: 'header', footer: 'footer',
    aside: 'aside', table: 'table', fieldset: 'group'};
  const LISTS = new Set(['ul', 'ol', 'menu']);
  const INLINE = new Set(['inline', 'inline-block', 'inline-flex', 'inline-grid', 'contents', 'ruby']);
  const SKIPPED = new Set(['script', 'style', 'noscript', 'template', 'head', 'meta', 'link', 'title']);
  const COLLAPSE = 25, SHOWN = 20, NAME = 80, LINE = 300;
  const VIEW = 12000, PROSE = 2;  // characters a whole view holds before its runs of text show their start only
  const SCENE = 100;  // things a scene lists before the rest go to part=
  const GLYPHS = /[\uE000-\uF8FF]|[\uDB80-\uDBFF][\uDC00-\uDFFF]/g;  // icon fonts' glyphs: pictures, not words
  // per view: every line with an id gets its box; where this world's window is in the tab's (a frame of another site)
  let boxes = false, origin = [0, 0];

  const clean = text => (text || '').replace(GLYPHS, '').replace(/\s+/g, ' ').trim();
  const cut = (text, limit) => text.length > limit ? text.slice(0, limit - 1) + '…' : text;
  const quote = text => '"' + text.replace(/"/g, "'") + '"';
  const style = el => el.ownerDocument.defaultView.getComputedStyle(el);

  function idOf(el) {
    if (!ids.has(el)) {
      next += 1;
      ids.set(el, next);
      byId.set(next, new WeakRef(el));
    }
    return ids.get(el);
  }
  function get(id) {
    const el = byId.get(Number(String(id).replace(/^e/, '')))?.deref();
    return el && el.isConnected ? el : null;
  }
  function rendered(el) {  // laid out on the page (display: contents has no box of its own: what is in it has)
    if (style(el).display === 'contents') {
      const up = el.parentElement || el.getRootNode().host;
      return !up || rendered(up);
    }
    return el.checkVisibility ? el.checkVisibility() : el.getClientRects().length > 0;
  }
  function shown(el) {  // and seen: visibility: hidden is not, though what is in it can be again
    return rendered(el) && style(el).visibility === 'visible';
  }
  function words(doc) {  // what the page shows as words, as Chrome lays it out (its frames of the site too)
    let text = doc.body ? doc.body.innerText || '' : '';
    for (const frame of doc.querySelectorAll('iframe, frame')) {
      const inner = safeDoc(frame);
      if (inner) text += '\n' + words(inner);
    }
    return text;
  }
  function deepActive() {
    let active = document.activeElement;
    while (active) {
      const inner = active.shadowRoot?.activeElement ||
        (active.tagName === 'IFRAME' && safeDoc(active)?.activeElement);
      if (!inner || inner === active) break;
      active = inner;
    }
    return active;
  }
  function safeDoc(frame) {
    try { return frame.contentDocument; } catch (e) { return null; }
  }
  function children(node) {
    if (node.nodeType === 1 && node.shadowRoot) return node.shadowRoot.childNodes;
    if (node.tagName === 'SLOT') {
      const assigned = node.assignedNodes({flatten: true});
      return assigned.length ? assigned : node.childNodes;
    }
    return node.childNodes;
  }

  function edges(el) {  // [left, top, right, bottom] in the tab's window now, in page pixels
    const r = el.getBoundingClientRect(), [ox, oy] = frameOffset(el);
    const x = origin[0] + ox + r.left, y = origin[1] + oy + r.top;
    return [x, y, x + r.width, y + r.height];
  }
  function box(el) {  // where it is in the tab's window now, in page pixels
    const r = el.getBoundingClientRect(), [ox, oy] = frameOffset(el);
    return `@${Math.round(origin[0] + ox + r.left)},${Math.round(origin[1] + oy + r.top)} ` +
      `${Math.round(r.width)}x${Math.round(r.height)}`;
  }
  function fileOf(url, el) {  // a picture's file name: what the page itself calls it
    if (!url || url.startsWith('data:')) return '';
    try { return cut(decodeURIComponent(new URL(url, el.baseURI).pathname.split('/').pop()), 40); } catch (e) { return ''; }
  }
  function pictureOf(el, deep = true) {  // the name of the picture it shows: an image's file, an icon's symbol
    const tag = el.tagName.toLowerCase();
    if (tag === 'img') return fileOf(el.currentSrc || el.getAttribute('src'), el);
    if (tag === 'svg') {
      const use = el.querySelector('use'), href = use && (use.getAttribute('href') || use.getAttribute('xlink:href'));
      if (href) return cut(href.split('/').pop(), 40);
      return clean(el.querySelector('title')?.textContent);
    }
    const s = style(el);
    for (const value of [s.backgroundImage, s.maskImage || s.webkitMaskImage]) {
      const found = /url\(["']?([^"')]+)/.exec(value || '');
      const file = found && fileOf(found[1], el);
      if (file) return file;
    }
    if (deep)
      for (const inner of el.querySelectorAll('img, svg'))
        if (shown(inner)) { const file = pictureOf(inner, false); if (file) return file; }
    return '';
  }
  function painted(el) {  // it shows a picture of its own: an image, an icon, a drawing, a background picture
    const tag = el.tagName.toLowerCase();
    if (['img', 'canvas', 'video', 'picture'].includes(tag)) return true;
    if (tag === 'svg') return !!el.querySelector('path, rect, circle, ellipse, line, polyline, polygon, use, image, text');
    const s = style(el);
    return /url\(/.test(s.backgroundImage) || /url\(/.test(s.maskImage || s.webkitMaskImage || '');
  }
  const hashed = part => part.length >= 5 && /\d/.test(part) && /[a-z]/i.test(part);  // a build's hash: b359d5b
  function classWords(el) {  // its classes, less what a build adds to them (cc-button_b359d5b: .cc-button)
    const out = [];
    for (const token of (el.getAttribute('class') || '').split(/\s+/)) {
      if (!token || hashed(token.split(/[-_]/)[0])) continue;
      const kept = token.replace(/[-_]+([a-z0-9]+)/gi, (all, part) => hashed(part) ? '' : all);
      if (kept.length > 1) out.push('.' + kept);
    }
    return out.slice(0, 4).join('');
  }
  function looks(el) {  // a wordless thing as the page calls it: its picture, its classes, else its colour
    const named = clean(el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('alt'));
    const picture = named || pictureOf(el), classes = classWords(el), tag = el.tagName.toLowerCase();
    let text = [picture && quote(cut(picture, NAME)), (tag.includes('-') ? tag : '') + classes].filter(Boolean).join(' ');
    if (!classes) {
      const colour = style(el).backgroundColor;
      if (colour && !/^(transparent|rgba\(0, 0, 0, 0\))$/.test(colour)) text += (text ? ' ' : '') + `(${colour})`;
    }
    return text || tag;
  }
  function wordless(el) {  // shows something without words (a picture, a block, an icon) and is no field
    const tag = el.tagName.toLowerCase();
    if (SKIPPED.has(tag) || ['input', 'select', 'textarea', 'option', 'iframe', 'frame'].includes(tag) ||
        secrets.has(el) || (tag === 'svg' && !painted(el))) return false;
    const words = tag === 'svg' ? [...el.querySelectorAll('text')].map(t => t.textContent).join('') : el.textContent;
    if (clean(words)) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 4 && r.height >= 4 && shown(el);
  }
  function sceneOf(el) {  // three or more wordless things side by side, most of what it holds: a board, a grid of
    // cells, a map's markers, a row of icons. Its things, or null
    const kids = [...children(el)].filter(c => c.nodeType === 1 && !SKIPPED.has(c.tagName.toLowerCase()));
    if (kids.filter(c => !clean(c.textContent)).length < 3) return null;  // before any layout is asked for
    const seen = kids.filter(shown), things = seen.filter(wordless);
    return things.length >= 3 && things.length * 2 >= seen.length ? things : null;
  }
  function thingLine(el) {  // a wordless thing that is not a control: what it shows, as the page calls it, and where
    const tag = el.tagName.toLowerCase();
    if (tag === 'canvas') return `canvas e${idOf(el)} ${box(el)} (a picture shows it)`;
    if (tag === 'video') return `video e${idOf(el)}${el.title ? ' ' + quote(el.title) : ''} [${el.paused ? 'paused' : 'playing'}] ${box(el)}`;
    return `${painted(el) ? 'picture' : 'shape'} e${idOf(el)} ${looks(el)} ${box(el)}`;
  }
  function role(el) {
    const given = (el.getAttribute('role') || '').split(' ')[0];
    if (given) return given;
    const tag = el.tagName.toLowerCase();
    if (tag === 'a' && el.hasAttribute('href')) return 'link';
    if (tag === 'button' || tag === 'summary') return 'button';
    if (tag === 'select') return 'select';
    if (tag === 'textarea') return 'textbox';
    if (tag === 'input') {
      const type = (el.type || 'text').toLowerCase();
      if (type === 'hidden') return '';
      if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
      if (type === 'checkbox' || type === 'radio') return type;
      if (type === 'range') return 'slider';
      if (type === 'file') return 'file input';
      if (['date', 'time', 'datetime-local', 'month', 'week', 'color'].includes(type)) return type + ' input';
      return type === 'search' ? 'searchbox' : 'textbox';
    }
    if (el.isContentEditable && !(el.parentElement && el.parentElement.isContentEditable)) return 'editable';
    return '';
  }
  function pointer(el) {
    const cursor = style(el).cursor;
    if (cursor !== 'pointer') return false;
    const parent = el.parentElement || el.getRootNode().host;
    return !parent || style(parent).cursor !== 'pointer';
  }
  function active(el) {
    const r = role(el);
    if (ACTIVE_ROLES.has(r) || ['select', 'file input', 'editable', 'slider'].includes(r) || r.endsWith(' input'))
      return r;
    if (el.disabled === undefined && (el.hasAttribute('onclick') || (el.tabIndex >= 0 && el.hasAttribute('tabindex')))
        && !GROUP_ROLES[r]) return 'clickable';
    if (!r && pointer(el)) return 'clickable';
    return '';
  }
  function textOf(el, limit = NAME, skip = null) {
    let out = '';
    (function each(node) {
      for (const child of children(node)) {
        if (out.length > limit * 2) return;
        if (child === skip || secrets.has(child)) continue;
        if (child.nodeType === 3) out += child.textContent;
        else if (child.nodeType === 1 && !SKIPPED.has(child.tagName.toLowerCase()) &&
                 child.getAttribute('aria-hidden') !== 'true' && shown(child)) {
          if (child.tagName === 'IMG' && child.alt) out += ' ' + child.alt + ' ';
          else each(child);
          if (!INLINE.has(style(child).display)) out += ' ';
        }
      }
    })(el);
    return cut(clean(out), limit);
  }
  function nameOf(el) {
    const label = clean(el.getAttribute('aria-label'));
    if (label) return cut(label, NAME);
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const text = clean(by.split(/\s+/).map(id => {
        const target = el.getRootNode().getElementById?.(id) || el.ownerDocument.getElementById(id);
        return target ? textOf(target) : '';
      }).join(' '));
      if (text) return cut(text, NAME);
    }
    if (el.labels && el.labels.length) {
      const text = clean([...el.labels].map(l => textOf(l, NAME, el)).join(' '));
      if (text) return cut(text, NAME);
    }
    const tag = el.tagName.toLowerCase();
    if (tag === 'input' && ['submit', 'button', 'reset'].includes(el.type)) return cut(clean(el.value) || el.type, NAME);
    if (tag === 'img' || (tag === 'input' && el.type === 'image')) return cut(clean(el.alt), NAME);
    if (!['input', 'textarea', 'select'].includes(tag)) {
      const text = textOf(el);
      if (text) return text;
    }
    const svgTitle = el.querySelector?.('svg title');
    return cut(clean(el.getAttribute('title') || el.getAttribute('placeholder') || el.getAttribute('aria-placeholder')
      || el.querySelector?.('img[alt]')?.alt || svgTitle?.textContent || '') ||
      (['input', 'textarea', 'select'].includes(tag) ? '' : pictureOf(el)), NAME);  // an icon's own name
  }
  function href(el) {
    const link = el.getAttribute('href');
    if (!link || link.startsWith('javascript:') || link === '#') return '';
    try {
      const url = new URL(link, el.baseURI);
      return cut(url.origin === location.origin ? url.pathname + url.search + url.hash : url.href, NAME);
    } catch (e) { return ''; }
  }
  function describe(el, full) {
    const r = active(el) || role(el), tag = el.tagName.toLowerCase(), states = [];
    let value = null, extra = '';
    const aria = name => el.getAttribute('aria-' + name);
    if (el.disabled || aria('disabled') === 'true') states.push('disabled');
    if (tag === 'input' && (el.type === 'checkbox' || el.type === 'radio')) states.push(el.checked ? 'checked' : 'not checked');
    else if (aria('checked')) states.push(aria('checked') === 'true' ? 'checked' : aria('checked') === 'mixed' ? 'mixed' : 'not checked');
    if (aria('expanded')) states.push(aria('expanded') === 'true' ? 'expanded' : 'collapsed');
    if (aria('selected') === 'true' || (tag === 'option' && el.selected)) states.push('selected');
    if (aria('pressed') === 'true') states.push('pressed');
    if (el.required || aria('required') === 'true') states.push('required');
    if (el.readOnly || aria('readonly') === 'true') states.push('read-only');
    if (aria('invalid') === 'true') states.push('invalid');
    if (el === deepActive()) states.push('focused');
    if (r === 'file input' && !shown(el)) states.push('hidden');
    if (secrets.has(el)) {
      value = `(filled with the user's ${secrets.get(el)})`;  // not what, nor how long
    } else if (tag === 'select') {
      const options = [...el.options];
      value = el.selectedOptions[0] ? clean(el.selectedOptions[0].text) : '';
      const listed = full ? options : options.slice(0, 12);
      extra = ' (options: ' + listed.map(o => cut(clean(o.text), 40)).join(' | ') +
        (options.length > listed.length ? ` | … ${options.length - listed.length} more` : '') + ')';
    } else if (tag === 'input' || tag === 'textarea') {
      if (el.type === 'password') value = el.value ? `(${el.value.length} characters)` : null;
      else if (!['checkbox', 'radio', 'submit', 'button', 'reset', 'image', 'file'].includes(el.type))
        value = el.value ? cut(el.value.replace(/\s+/g, ' '), full ? 2000 : 120) : null;
      if (el.type === 'range') extra = ` (${el.min || 0}-${el.max || 100})`;
      if (el.type === 'file') extra = el.files && el.files.length ? ` (${[...el.files].map(f => f.name).join(', ')})` :
        (el.accept ? ` (accepts ${el.accept})` : '');
    } else if (r === 'editable') {
      value = cut(clean(el.innerText), full ? 4000 : 200) || null;
    } else if (aria('valuenow')) {
      value = aria('valuetext') || aria('valuenow');
    }
    if (tag === 'a') extra = href(el) ? ` -> ${href(el)}` : '';
    return {role: r || tag, name: nameOf(el), states, value, extra};
  }
  function token(el, full, labels, placed = false) {
    // {t: what it is, x: what a line of its own adds (a link's address, a list's options)}; placed: with its box
    const d = describe(el, full), id = idOf(el);
    labels[id] = d.role + (d.name ? ' ' + quote(d.name) : '');
    const classes = d.name || d.value !== null ? '' : classWords(el);  // nothing else says what it is
    return {t: `${d.role} e${id}` + (d.name ? ' ' + quote(d.name) : '') + (classes ? ' ' + classes : '') +
      (d.states.length ? ` [${d.states.join(', ')}]` : '') + (d.value !== null ? ` = ${quote(d.value)}` : '') +
      (placed || boxes ? ' ' + box(el) : ''), x: d.extra};
  }

  function build(root, options) {
    const lines = [], labels = {}, full = !!options.full;
    const layouts = [];  // each scene's box and its things': browser.py finds the slots of one laid out evenly
    let line = null;
    const flush = () => {
      if (line && line.parts.some(p => typeof p !== 'string' || p.trim())) lines.push(line);
      line = null;
    };
    const add = (part, depth) => {
      if (!line) line = {depth, parts: []};
      line.parts.push(part);
    };
    const head = (text, depth) => { flush(); lines.push({depth, parts: [text], head: true}); };

    function group(el, r) {
      const tag = el.tagName.toLowerCase();
      if (tag === 'dialog' && !el.open) return '';
      const given = el.getAttribute('role');
      if (given) return GROUP_ROLES[given.split(' ')[0]] || '';
      if (tag === 'header' || tag === 'footer') {  // only the page's own, not each article's
        const outer = el.parentElement && el.parentElement.closest('article, section, main, aside, nav');
        if (outer) return '';
      }
      return GROUP_TAGS[tag] || '';
    }
    function items(el) {
      return [...children(el)].filter(c => c.nodeType === 1 && shown(c));
    }
    function visit(el, depth) {
      const tag = el.tagName.toLowerCase();
      if (SKIPPED.has(tag)) return;
      const r = active(el);
      if (!shown(el)) {  // a file input is often hidden behind a button of the page's own: it still takes files
        if (r === 'file input') { flush(); add(token(el, full, labels), depth); flush(); }
        else if (rendered(el))  // visibility: hidden, which what is in it can undo
          for (const child of children(el)) if (child.nodeType === 1) visit(child, depth);
        return;
      }
      // hidden from screen readers and without words (icons, decoration): only what can be used; words that are
      // shown are read (a bot's speech bubble)
      if (el.getAttribute('aria-hidden') === 'true' && !r && !textOf(el)) {
        for (const child of el.querySelectorAll('a[href], button, input, select, textarea, [role], [tabindex]'))
          if (active(child) && shown(child)) { flush(); add(token(child, full, labels), depth); flush(); }
        return;
      }
      const display = style(el).display, block = !INLINE.has(display);
      if (tag === 'iframe' || tag === 'frame') {
        const doc = safeDoc(el), title = clean(el.title || el.name || '');
        if (!doc || !doc.body) {
          let host = '';
          try { host = new URL(el.src, location.href).host; } catch (e) {}
          if (marks.has(el)) {
            head(`frame${title ? ' ' + quote(title) : ''} (another site${host ? ': ' + host : ''})`, depth);
            head(`⟦frame ${marks.get(el)}⟧`, depth + 1);
            return;
          }
          head(`frame${title ? ' ' + quote(title) : ''} (another site${host ? ': ' + host : ''}; not readable here: ` +
               `a picture shows it) ${box(el)}`, depth);
          return;
        }
        watch(doc);
        head(`frame${title ? ' ' + quote(title) : ''}`, depth);
        walk(doc.body, depth + 1);
        flush();
        return;
      }
      if (r) {
        const inner = el.querySelector?.('a[href], button, input, select, textarea, [role=button], [role=link], [role=checkbox], [onclick]');
        if (inner && r === 'clickable' && shown(inner)) {  // a clickable card with links and buttons in it
          const card = token(el, full, labels);
          head(card.t + card.x, depth);
          walk(el, depth + 1);
          flush();
          return;
        }
        if (block) flush();
        add(token(el, full, labels), depth);
        if (block) flush();
        return;
      }
      if (tag === 'img' && clean(el.alt)) { add(`img ${quote(cut(clean(el.alt), NAME))}`, depth); return; }
      if (tag === 'canvas' || tag === 'video') { labels[idOf(el)] = tag; head(thingLine(el), depth); return; }
      if (tag === 'svg') { const words = textOf(el, LINE); if (words) { flush(); add(words, depth); flush(); } return; }
      if (tag === 'label' && el.control) {  // its words are the field's name: only what is in it
        for (const child of el.querySelectorAll('*'))  // a hidden file input behind its label still takes files
          if (active(child) && (shown(child) || active(child) === 'file input')) add(token(child, full, labels), depth);
        return;
      }
      const heading = /^h[1-6]$/.test(tag) ? Number(tag[1]) : el.getAttribute('role') === 'heading' ?
        Number(el.getAttribute('aria-level') || 2) : 0;
      if (heading) {
        flush();
        add('#'.repeat(heading) + ' ', depth);
        walk(el, depth);
        flush();
        return;
      }
      const things = sceneOf(el);
      if (things) {  // each thing with its place; what has words in it is read as anywhere
        const id = idOf(el), name = clean(el.getAttribute('aria-label'));
        const what = `${name ? quote(name) + ' ' : ''}${(tag.includes('-') ? tag : '') + classWords(el)}`.trim();
        labels[id] = 'scene' + (what ? ' ' + what : '');
        head(`scene e${id}${what ? ' ' + what : ''} ${box(el)}`, depth);
        layouts.push({id, box: edges(el), things: things.map(t => [idOf(t), ...edges(t)])});
        const among = new Set(things);
        let listed = 0, more = 0;
        for (const child of children(el)) {
          if (child.nodeType === 3) { if (clean(child.textContent)) add(clean(child.textContent), depth + 1); continue; }
          if (child.nodeType !== 1) continue;
          if (!among.has(child)) { flush(); visit(child, depth + 1); flush(); }
          else if (full || listed < SCENE) { listed++; thing(child, depth + 1, true); }
          else more++;
        }
        if (more) head(`… ${more} more: browser_view part=e${id}`, depth + 1);
        flush();
        return;
      }
      const kind = group(el);
      const list = LISTS.has(tag) || ['list', 'listbox', 'menu', 'menubar', 'tablist', 'tree', 'grid', 'table'].includes(el.getAttribute('role'));
      const rows = tag === 'table' ? [...el.querySelectorAll(':scope > tr, :scope > * > tr')] : null;
      const entries = rows || (list ? items(el) : null);
      const collapsed = entries && !full && entries.length > COLLAPSE;
      if (kind || collapsed) {
        const name = clean(el.getAttribute('aria-label')) || (tag === 'fieldset' ? textOf(el.querySelector('legend') || el, NAME) : '');
        const what = (kind || 'list') + (name ? ' ' + quote(name) : '');
        if (collapsed) labels[idOf(el)] = what;
        head(what + (collapsed ? ` e${idOf(el)} (${entries.length} items)` : ''), depth);
        if (collapsed) {
          if (rows) for (const row of entries.slice(0, SHOWN)) { visit(row, depth + 1); flush(); }
          else for (const child of entries.slice(0, SHOWN)) { visit(child, depth + 1); flush(); }
          head(`… ${entries.length - SHOWN} more: browser_view part=e${idOf(el)}`, depth + 1);
        } else {
          walk(el, depth + 1);
        }
        flush();
        return;
      }
      if (display === 'list-item' || tag === 'li') { flush(); add('- ', depth); walk(el, depth); flush(); return; }
      if (display === 'table-row' || tag === 'tr') {
        flush();
        walk(el, depth);
        if (line) line.row = true;  // a table's row, not prose
        flush();
        return;
      }
      if (display === 'table-cell' || tag === 'td' || tag === 'th') {
        if (line && line.parts.length) add(' | ', depth);
        walk(el, depth);
        return;
      }
      if (block) flush();
      walk(el, depth);
      if (block) flush();
    }
    function thing(el, depth, top) {  // a scene's wordless thing, and the pictures and controls in it
      const control = active(el);
      if (control || top || (painted(el) && looks(el) !== el.tagName.toLowerCase())) {
        flush();
        if (control) add(token(el, full, labels, true), depth);
        else {
          const line = thingLine(el);
          labels[idOf(el)] = line.split(' @')[0].replace(/ e\d+/, '');
          head(line, depth);
        }
        flush();
        depth += 1;
      }
      if (['svg', 'canvas', 'video', 'img'].includes(el.tagName.toLowerCase())) return;  // its insides are its picture
      for (const child of children(el))
        if (child.nodeType === 1 && wordless(child)) thing(child, depth, false);
        else if (child.nodeType === 1) { flush(); visit(child, depth); flush(); }  // words and fields, as anywhere
    }
    function walk(node, depth) {
      for (const child of children(node)) {
        if (child.nodeType === 3) {
          const text = child.textContent.replace(GLYPHS, '').replace(/\s+/g, ' ');
          if (options.texts && text.trim() && child.parentElement)  // each piece of text with its element's id
            add(` ${text.trim()} ⟨e${idOf(child.parentElement)}⟩ `, depth);
          else if (text.trim() || (line && line.parts.length)) add(text, depth);
        } else if (child.nodeType === 1) visit(child, depth);
      }
    }
    if (root === document.body || root === document.documentElement) walk(document.body, 0);
    else visit(root, 0);
    flush();
    let out = [];
    for (const item of lines) {
      if (item.head) { out.push({depth: item.depth, text: item.parts[0]}); continue; }
      // things without words between them (a row of fields, a toolbar) each get a line of their own, saying all of
      // themselves (after a heading's #s or a list's -); things in a sentence stay in it, [in brackets]
      const tokens = item.parts.filter(p => typeof p !== 'string');
      const words = item.parts.filter(p => typeof p === 'string').join('');
      const prefix = (words.match(/^\s*(#+ |- )/) || ['', ''])[1];
      if (tokens.length && !clean(words).replace(/^(#+|-)$/, '')) {
        tokens.forEach((token, index) => out.push({depth: item.depth, text: (index ? '' : prefix) + token.t + token.x}));
        continue;
      }
      let text = clean(item.parts.map(p => typeof p === 'string' ? p : `[${p.t}]`).join(''));
      if (!full) text = cut(text, LINE);
      if (text) out.push({depth: item.depth, text, prose: !item.row && !/^(#+ |- )/.test(text)});
    }
    if (!full && out.reduce((sum, item) => sum + item.text.length + item.depth * 2 + 1, 0) > VIEW) {
      // a long page: its prose is browser_read's; the view keeps its shape, what can be used, and how each run
      // of text begins
      const kept = [];
      for (let start = 0; start < out.length;) {
        if (!out[start].prose) { kept.push(out[start++]); continue; }
        let end = start;
        while (end < out.length && out[end].prose) end++;
        kept.push(...out.slice(start, start + PROSE));
        const rest = out.slice(start + PROSE, end);
        if (rest.length) {
          const links = rest.reduce((sum, item) => sum + (item.text.match(/\[[a-z ]+ e\d+/g) || []).length, 0);
          kept.push({depth: rest[0].depth, text: `… ${rest.length} more lines of text` +
            (links ? ` with ${links} links` : '') + ': browser_read reads them, find= finds words or a link'});
        }
        start = end;
      }
      out = kept;
    }
    return {lines: out, labels, layouts};
  }

  function frameOffset(el) {
    let x = 0, y = 0, view = el.ownerDocument.defaultView;
    while (view && view.frameElement) {
      const frame = view.frameElement, r = frame.getBoundingClientRect();
      x += r.left + frame.clientLeft;
      y += r.top + frame.clientTop;
      view = frame.ownerDocument.defaultView;
    }
    return [x, y];
  }
  function pathOf(el) {  // a way to the element in a page loaded again, where ids start anew
    const parts = [];
    for (let node = el; node && node.nodeType === 1 && node !== node.ownerDocument.documentElement;
         node = node.parentElement) {
      if (node.id && /^[A-Za-z][\w-]*$/.test(node.id)) { parts.unshift('#' + node.id); break; }
      let index = 1, sibling = node;
      while ((sibling = sibling.previousElementSibling)) if (sibling.tagName === node.tagName) index++;
      parts.unshift(`${node.tagName.toLowerCase()}:nth-of-type(${index})`);
    }
    return parts.join(' > ');
  }
  function short(el) {
    let node = el;
    while (node && node.nodeType === 1 && !active(node) && !group(node, '') && node !== document.body) node = node.parentElement;
    const target = node && node.nodeType === 1 && node !== document.body ? node : el;
    if (target === el && !active(el) && sceneOf(el)) {
      const name = clean(el.getAttribute('aria-label'));
      return `scene e${idOf(el)}${name ? ' ' + quote(name) : ''}`;
    }
    if (target === el && !active(el) && wordless(el)) return thingLine(el).split(' @')[0];
    const d = describe(target, false);
    const text = d.name || textOf(target, 60);
    return `${d.role} e${idOf(target)}${text ? ' ' + quote(text) : ''}`;
    function group(n) { return n.tagName && (GROUP_TAGS[n.tagName.toLowerCase()] || GROUP_ROLES[n.getAttribute('role')]); }
  }

  const api = {
    next: () => next,
    sync: n => { next = Math.max(next, n); },  // ids go on from the tab's latest, whichever world gave it
    menu: on => { menus = on; },
    mark(el, key) { marks.set(el, key); marked.set(key, new WeakRef(el)); },
    offsetOf(key) {  // where a marked frame's own top left is, in this world's window
      const el = marked.get(key)?.deref();
      if (!el || !el.isConnected) return null;
      const r = el.getBoundingClientRect(), s = style(el), [ox, oy] = frameOffset(el);
      return [ox + r.left + el.clientLeft + parseFloat(s.paddingLeft || 0),
              oy + r.top + el.clientTop + parseFloat(s.paddingTop || 0)];
    },
    changed: () => document.readyState === 'loading' ? 0 : performance.now() - lastChange,
    // nothing to see yet: an app that draws itself once its scripts ran (a spinner's drawing does not count)
    blank: () => location.href !== 'about:blank' && !clean(words(document)) &&
      !document.querySelector('img, canvas, video, iframe, embed, object, input, select, textarea'),
    view(options) {  // options.find is browser.py's, over every world's lines
      boxes = !!options.boxes;
      origin = options.origin || [0, 0];
      let root = document.body;
      if (options.part) {
        root = get(options.part);
        if (!root) return {gone: true};
      }
      let built;
      try { built = build(root || document.documentElement, {full: !!options.full, texts: !!options.texts}); }
      finally { boxes = false; }
      let text = built.lines.map(item => '  '.repeat(item.depth) + item.text).join('\n');
      const all = options.part ? 0 : clean(words(document)).length;
      if (text.length < 200 && all > 400)  // what the page is made of hides it from this reading (a check on it)
        text += `${text ? '\n' : ''}(This view misses most of the page's ${all} characters of words: browser_read ` +
          'reads them, and a picture shows the page.)';
      const doc = document.documentElement;
      return {text, labels: built.labels, layouts: built.layouts,
              next, title: document.title, url: location.href,
              scroll: [Math.round(scrollY), Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0),
                       innerHeight, innerWidth]};
    },
    locate(id, hitTest = true) {
      const el = get(id);
      if (!el) return {gone: true};
      el.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
      const r = el.getBoundingClientRect(), [ox, oy] = frameOffset(el);
      const tag = el.tagName.toLowerCase(), type = (el.type || '').toLowerCase();
      const info = {x: ox + r.left + r.width / 2, y: oy + r.top + r.height / 2, width: r.width, height: r.height,
        tag, type, label: describe(el, false).role + ' ' + quote(nameOf(el)),
        editable: (tag === 'input' && !['checkbox', 'radio', 'submit', 'button', 'reset', 'image', 'file', 'range', 'color',
          'date', 'time', 'datetime-local', 'month', 'week'].includes(type)) || tag === 'textarea' || el.isContentEditable,
        file: tag === 'input' && type === 'file', select: tag === 'select',
        check: tag === 'input' && (type === 'checkbox' || type === 'radio') ||
          ['checkbox', 'radio', 'switch'].includes(el.getAttribute('role')),
        checked: el.checked === true || el.getAttribute('aria-checked') === 'true',
        setter: tag === 'input' && ['range', 'color', 'date', 'time', 'datetime-local', 'month', 'week'].includes(type),
        disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true'};
      if (!r.width || !r.height) info.hidden = true;
      if (hitTest && !info.hidden) {
        const doc = el.ownerDocument;
        let hit = doc.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        while (hit && hit.shadowRoot) {
          const inner = hit.shadowRoot.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          if (!inner || inner === hit) break;
          hit = inner;
        }
        const related = hit && (hit === el || el.contains(hit) || hit.contains(el) || hit.control === el ||
          (el.labels && [...el.labels].includes(hit)) || el.getRootNode().host === hit ||
          (el.shadowRoot && el.shadowRoot.contains(hit)));
        if (hit && !related) info.covered = short(hit);
      }
      info.next = next;
      return info;
    },
    at(x, y) {  // what is at a point of the window (main-frame CSS pixels), for a click by point
      let hit = document.elementFromPoint(x, y);
      while (hit && hit.tagName === 'IFRAME' && safeDoc(hit)) {
        const r = hit.getBoundingClientRect();
        x -= r.left + hit.clientLeft;
        y -= r.top + hit.clientTop;
        hit = safeDoc(hit).elementFromPoint(x, y);
      }
      if (hit && hit.tagName === 'IFRAME' && marks.has(hit)) {  // a frame of another site: its own world says
        const r = hit.getBoundingClientRect();
        return {frame: marks.get(hit), x: x - r.left - hit.clientLeft, y: y - r.top - hit.clientTop, next};
      }
      while (hit && hit.shadowRoot) {
        const inner = hit.shadowRoot.elementFromPoint(x, y);
        if (!inner || inner === hit) break;
        hit = inner;
      }
      return {label: hit && hit !== document.documentElement ? short(hit) : '', next};
    },
    element: id => get(id),
    sight(seen) {  // draws what she was given over the page (ids and their boxes, a scene's slots), or none (null);
      // in a closed shadow root that takes no pointer, out of her views and of what she is told changed
      if (!seen) { if (sight) sight.remove(); sight = sightRoot = null; return; }
      if (!sight) {
        sight = document.createElement('milk-sight');
        sightRoot = sight.attachShadow({mode: 'closed'});
        sight.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;overflow:visible;' +
          'pointer-events:none;z-index:2147483647;display:block';
      }
      const shadow = document.createElement('div');
      const dx = scrollX, dy = scrollY, parts = [];
      const place = (l, t, w, h, css) => `<div style="position:absolute;left:${l + dx}px;top:${t + dy}px;` +
        `width:${w}px;height:${h}px;${css}"></div>`;
      for (const id of seen.ids || []) {
        const el = get(id);
        if (!el) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) continue;
        parts.push(place(r.left, r.top, r.width, r.height, 'outline:2px solid rgba(226,48,72,.85);' +
          'background:rgba(226,48,72,.06)'));
        parts.push(`<div style="position:absolute;left:${r.left + dx}px;top:${Math.max(0, r.top + dy - 14)}px;` +
          'font:600 11px/14px system-ui;color:#fff;background:rgba(160,20,40,.9);padding:0 3px;' +
          `border-radius:3px;white-space:nowrap">e${id}</div>`);
      }
      for (const grid of seen.grids || []) {
        const [left, right, top, bottom] = [grid.xs[0], grid.xs.at(-1), grid.ys[0], grid.ys.at(-1)];
        for (const x of grid.xs) parts.push(place(x, top, 0, bottom - top, 'border-left:2px dashed rgba(40,120,255,.9)'));
        for (const y of grid.ys) parts.push(place(left, y, right - left, 0, 'border-top:2px dashed rgba(40,120,255,.9)'));
        grid.ys.slice(0, -1).forEach((y, row) => grid.xs.slice(0, -1).forEach((x, column) => parts.push(
          `<div style="position:absolute;left:${x + dx + 2}px;top:${y + dy + 1}px;font:600 10px/12px system-ui;` +
          `color:rgba(20,80,200,.95)">r${row + 1}c${column + 1}</div>`)));
      }
      shadow.innerHTML = parts.join('');
      sightRoot.replaceChildren(shadow);
      if (!sight.isConnected) document.documentElement.appendChild(sight);
    },
    veil(hidden) { if (sight) sight.style.display = hidden ? 'none' : 'block'; },  // out of her own pictures
    boxOf(id) {  // [x, y, width, height] of a thing in this world's window, not brought into view
      const el = get(id);
      if (!el) return null;
      const r = el.getBoundingClientRect(), [ox, oy] = frameOffset(el);
      return [ox + r.left, oy + r.top, r.width, r.height];
    },
    signature(id) {  // what a field is, to know it again just before what the user typed goes into it
      const el = get(id);
      if (!el) return null;
      return {tag: el.tagName.toLowerCase(), type: (el.type || '').toLowerCase(), name: el.getAttribute('name') || '',
              key: el.id || '', autocomplete: el.getAttribute('autocomplete') || '', origin: location.origin};
    },
    fillSecret(id, name, value) {  // into this field only: focused here, checked focused, then typed as text input
      const el = get(id);
      if (!el) return {error: 'the field is not on the page any more'};
      const doc = el.ownerDocument;
      el.focus({preventScroll: true});
      if (doc.activeElement !== el && el.getRootNode().activeElement !== el)
        return {error: 'the field did not take the focus (the page moved it)'};
      if (el.isContentEditable) {
        const range = doc.createRange();
        range.selectNodeContents(el);
        doc.getSelection().removeAllRanges();
        doc.getSelection().addRange(range);
      } else if (el.select) el.select();
      const now = () => el.isContentEditable ? el.innerText : el.value;
      let typed = false;
      try { typed = doc.execCommand('insertText', false, value); } catch (e) { typed = false; }
      if ((!typed || now() !== value) && !el.isContentEditable) {  // as the page's own code would set it
        const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
        el.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText'}));
      }
      el.dispatchEvent(new Event('change', {bubbles: true}));
      secrets.set(el, name);
      holds = true;
      el.style.setProperty('-webkit-text-security', 'disc', 'important');  // a picture of it shows dots
      const plain = text => text.replace(/[\s-]/g, '');
      return {ok: true, reshaped: now() !== value && plain(now()) !== plain(value)};
    },
    focused() {  // what a key press presses: the focused control, and for Enter in a field its form's submit button
      const el = deepActive();
      if (!el || el === document.body || el === document.documentElement) return null;
      const out = {label: describe(el, false).role + ' ' + quote(nameOf(el))};
      const form = el.form || el.closest?.('form');
      const submit = form && form.querySelector('button:not([type]), button[type=submit], input[type=submit], input[type=image]');
      if (submit) out.submit = 'button ' + quote(nameOf(submit));
      return out;
    },
    parts(wanted) {  // [[id, path]]: what each part of an order says now, where it is in the page, how to find it again
      const doc = document.documentElement;
      return wanted.map(([id, path]) => {
        let el = id ? get(id) : null;
        if (!el && path) { try { el = document.querySelector(path); } catch (e) { el = null; } }
        if (!el) return {gone: true};
        const tag = el.tagName.toLowerCase();
        const text = tag === 'select' ? clean(el.selectedOptions[0]?.text || '') :
          (tag === 'input' || tag === 'textarea') ? (secrets.has(el) ? '' : clean(el.value)) : clean(el.innerText || el.textContent);
        const r = el.getBoundingClientRect(), [ox, oy] = frameOffset(el);
        return {text: cut(text, 400), id: idOf(el), path: pathOf(el),
                rect: [Math.round(ox + r.left + scrollX), Math.round(oy + r.top + scrollY), Math.round(r.width),
                       Math.round(r.height)], page: [doc.scrollWidth, doc.scrollHeight]};
      });
    },
    flash(id) {  // the user looks where a number came from: it in view, outlined for a moment
      const el = get(id);
      if (!el) return false;
      el.scrollIntoView({block: 'center', behavior: 'instant'});
      const before = el.style.outline;
      el.style.outline = '3px solid #ac3232';
      setTimeout(() => { el.style.outline = before; }, 2500);
      return true;
    },
    focus(id) {
      const el = get(id);
      if (!el) return false;
      el.focus({preventScroll: true});
      if (el.isContentEditable) {
        const range = el.ownerDocument.createRange();
        range.selectNodeContents(el);
        const selection = el.ownerDocument.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
      } else if (el.select) el.select();
      return true;
    },
    value(id) {
      const el = get(id);
      return el ? (el.isContentEditable ? el.innerText : el.value) : null;
    },
    choose(id, wanted) {
      const el = get(id);
      if (!el) return {gone: true};
      const set = (proto, value) => Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
      if (el.tagName === 'SELECT') {
        const options = [...el.options], text = String(wanted).trim().toLowerCase();
        const option = options.find(o => clean(o.text).toLowerCase() === text) ||
          options.find(o => o.value.toLowerCase() === text) || options.find(o => clean(o.text).toLowerCase().includes(text));
        if (!option) return {error: `No option ${quote(String(wanted))}. Options: ` + options.map(o => clean(o.text)).join(' | ')};
        set(HTMLSelectElement.prototype, option.value);
        option.selected = true;
      } else {
        set(HTMLInputElement.prototype, String(wanted));
        if (el.value !== String(wanted)) return {error: `It did not take ${quote(String(wanted))} (it shows ${quote(el.value)}).`};
      }
      el.dispatchEvent(new Event('input', {bubbles: true}));
      el.dispatchEvent(new Event('change', {bubbles: true}));
      return {value: el.tagName === 'SELECT' ? clean(el.selectedOptions[0]?.text || '') : el.value};
    },
    scrollBy(id, pages) {
      const el = id ? get(id) : null;
      if (id && !el) return {gone: true};
      const target = el || document.scrollingElement || document.documentElement;
      const before = el ? el.scrollTop : scrollY;
      if (pages === 'top' || pages === 'bottom') {
        const top = pages === 'top' ? 0 : target.scrollHeight;
        el ? el.scrollTo({top, behavior: 'instant'}) : window.scrollTo({top, behavior: 'instant'});
      } else {
        const by = Number(pages) * (el ? el.clientHeight : innerHeight) * 0.85;
        el ? el.scrollBy({top: by, behavior: 'instant'}) : window.scrollBy({top: by, behavior: 'instant'});
      }
      const after = el ? el.scrollTop : scrollY;
      return {moved: Math.round(after - before), at: Math.round(after),
              end: Math.round((el ? el.scrollHeight - el.clientHeight : document.documentElement.scrollHeight - innerHeight))};
    },
    has(text) {
      const wanted = String(text).toLowerCase();
      const docs = [document, ...[...document.querySelectorAll('iframe')].map(safeDoc).filter(Boolean)];
      return docs.some(doc => (doc.body?.innerText || '').toLowerCase().includes(wanted));
    },
    read() {
      const out = [];
      let line = '';
      const flush = () => { if (clean(line)) out.push(clean(line)); line = ''; };
      (function each(node, silent) {  // silent: its own text is not seen (visibility: hidden)
        for (const child of children(node)) {
          if (child.nodeType === 3) { if (!silent) line += child.textContent; continue; }
          if (child.nodeType !== 1) continue;
          const tag = child.tagName.toLowerCase();
          if (SKIPPED.has(tag) || !rendered(child) || secrets.has(child)) continue;
          if (!shown(child)) { each(child, true); continue; }
          if (tag === 'iframe') {
            const doc = safeDoc(child);
            if (doc?.body) { flush(); each(doc.body); flush(); }
            else if (marks.has(child)) { flush(); out.push(`⟦frame ${marks.get(child)}⟧`); }
            continue;
          }
          const display = style(child).display;  // a table's cells stay on their row's line
          const block = !INLINE.has(display) && display !== 'table-cell';
          if (block) flush();
          if (/^h[1-6]$/.test(tag)) { line += '#'.repeat(Number(tag[1])) + ' '; each(child); flush(); out.push(''); continue; }
          if (tag === 'li') { line += '- '; each(child); flush(); continue; }
          if (tag === 'a' && href(child)) {
            const text = textOf(child, 200);
            line += text ? ` [${text}](${child.href}) ` : '';
            continue;
          }
          if (tag === 'img' && clean(child.alt)) { line += ` [image: ${clean(child.alt)}] `; continue; }
          if (tag === 'td' || tag === 'th') { line += ' | '; each(child); continue; }
          if (tag === 'br') { flush(); continue; }
          each(child);
          if (block) { flush(); if (tag === 'p' || tag === 'section' || tag === 'article') out.push(''); }
        }
      })(document.body);
      flush();
      const text = out.join('\n').replace(/\n{3,}/g, '\n\n').trim();
      const all = words(document).replace(/\n{3,}/g, '\n\n').trim();
      // the walk missed most of it: Chrome's own words, unless they could hold what the user typed for her
      return !holds && clean(all).length > 2 * clean(text).length + 200 ? all : text;
    },
  };
  globalThis.__milk = api;
  return next;
})
