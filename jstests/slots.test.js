// Run with:  node --test jstests/
const test = require("node:test");
const assert = require("node:assert/strict");
const { list, label } = require("../static/js/shared/slots.js");

const rules = { opens: "07:00", closes: "17:00", min_hours: 3 };
const at = (text) => new Date(text);
const times = (slots) => slots.map((s) => s.time);
const enabled = (slots) => slots.filter((s) => !s.disabled).map((s) => s.time);

test("pickups run 7:00 AM to 4:30 PM and returns 7:00 AM to 5:00 PM, every 30 minutes", () => {
  const now = at("2026-11-23T06:00");
  const borrow = list(rules, "borrow", "2026-11-24", now, null);
  const back = list(rules, "return", "2026-11-24", now, null);
  assert.deepEqual([times(borrow)[0], times(borrow).at(-1), borrow.length], ["07:00", "16:30", 20]);
  assert.deepEqual([times(back)[0], times(back).at(-1), back.length], ["07:00", "17:00", 21]);
});

test("return times less than 3 hours after the pickup are grayed", () => {
  const slots = list(rules, "return", "2026-11-24", at("2026-11-23T06:00"), at("2026-11-24T09:00"));
  assert.equal(enabled(slots)[0], "12:00");
  assert.ok(slots.find((s) => s.time === "11:30").disabled);
});

test("a late pickup can come back the next morning", () => {
  const slots = list(rules, "return", "2026-11-25", at("2026-11-23T06:00"), at("2026-11-24T16:30"));
  assert.equal(enabled(slots)[0], "07:00");
});

test("times that have passed today are grayed", () => {
  const slots = list(rules, "borrow", "2026-11-24", at("2026-11-24T10:10"), null);
  assert.equal(enabled(slots)[0], "10:30");
});

test("no date means no times yet, and labels read like a clock", () => {
  assert.deepEqual(list(rules, "borrow", "", at("2026-11-24T10:10"), null), []);
  assert.deepEqual(["07:00", "12:30", "16:30"].map(label), ["7:00 AM", "12:30 PM", "4:30 PM"]);
});
