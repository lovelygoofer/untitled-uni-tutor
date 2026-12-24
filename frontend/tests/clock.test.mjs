import assert from "node:assert/strict";
import { test } from "node:test";

import { createClock } from "../lib/clock.mjs";

function fixture() {
  const f = { time: 1000, reads: 0, timers: new Map(), next: 1 };
  f.clock = createClock({
    read: () => {
      f.reads += 1;
      return f.time;
    },
    start: (tick) => {
      f.timers.set(f.next, tick);
      return f.next++;
    },
    stop: (id) => f.timers.delete(id),
  });
  f.advance = (time) => {
    f.time = time;
    for (const tick of f.timers.values()) tick();
  };
  return f;
}

test("reading the clock while rendering never reads the time", () => {
  const f = fixture();
  assert.equal(f.clock.now(), 0);
  f.clock.subscribe(() => {});
  assert.equal(f.reads, 1);
  f.time = 2000;
  assert.equal(f.clock.now(), 1000);
  assert.equal(f.clock.now(), 1000);
  assert.equal(f.reads, 1);
});

test("all subscribers share one timer and one instant, and it stops with the last", () => {
  const f = fixture();
  const seen = [];
  const offA = f.clock.subscribe(() => seen.push("a" + f.clock.now()));
  const offB = f.clock.subscribe(() => seen.push("b" + f.clock.now()));
  assert.equal(f.timers.size, 1);
  seen.length = 0;
  f.advance(3000);
  assert.deepEqual(seen, ["a3000", "b3000"]);
  offA();
  assert.equal(f.timers.size, 1);
  offB();
  assert.equal(f.timers.size, 0);
  f.time = 9000;
  f.clock.subscribe(() => {});
  assert.equal(f.clock.now(), 9000, "a new view starts from the current time");
});
