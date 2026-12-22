from pathlib import Path

FILES = {
    "package.json": '{\n  "name": "slots",\n  "version": "1.0.0",\n  "type": "module",\n  "scripts": { "test": "node --test" }\n}\n',
    "src/slots.js": '''// Free meeting slots of a day. Times are minutes since midnight.
export function parse(time) {
  const [hours, minutes] = time.split(":");
  return hours * 60 + minutes;
}

export function format(minutes) {
  return `${Math.floor(minutes / 60)}:${minutes % 60}`;
}

export function merge(busy) {
  const sorted = busy.sort();
  const result = [];
  for (const [start, end] of sorted) {
    const last = result[result.length - 1];
    if (last && start < last[1]) last[1] = end;
    else result.push([start, end]);
  }
  return result;
}

export function free(day, busy, length) {
  const slots = [];
  let from = parse(day[0]);
  for (const [start, end] of merge(busy.map((b) => b.map(parse)))) {
    if (start - from >= length) slots.push([format(from), format(start)]);
    from = end;
  }
  if (parse(day[1]) - from > length) slots.push([format(from), day[1]]);
  return slots;
}
''',
    "test/slots.test.js": '''import assert from "node:assert/strict";
import { test } from "node:test";
import { format, free, merge, parse } from "../src/slots.js";

test("times", () => {
  assert.equal(parse("09:30"), 570);
  assert.equal(format(545), "09:05");
});

test("merge joins meetings that touch or lie in each other", () => {
  assert.deepEqual(merge([[600, 660], [90, 120], [610, 630], [660, 700]]), [[90, 120], [600, 700]]);
});

test("merge leaves its input alone", () => {
  const busy = [[600, 660], [630, 700]];
  merge(busy);
  assert.deepEqual(busy, [[600, 660], [630, 700]]);
});

test("free slots", () => {
  assert.deepEqual(free(["09:00", "17:00"], [["12:00", "13:00"], ["09:00", "10:30"]], 60),
    [["10:30", "12:00"], ["13:00", "17:00"]]);
  assert.deepEqual(free(["09:00", "10:00"], [], 60), [["09:00", "10:00"]]);
});
''',
}
for name, text in FILES.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text, encoding="utf-8")
Path("..", "slots.test.js").write_text(FILES["test/slots.test.js"], encoding="utf-8")
