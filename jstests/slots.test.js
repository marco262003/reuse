// Run with:  node --test jstests/
const test = require("node:test");
const assert = require("node:assert/strict");
const { list, label, peak } = require("../static/js/shared/slots.js");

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

// Booked units, the same way the server counts them (half-open: a booking's end moment is free).
const B = [{ start: "2027-01-01T07:00", end: "2027-01-04T07:00", quantity: 3 }];

test("a booked span counts, and its end moment is free", () => {
  assert.equal(peak(B, at("2027-01-02T09:00"), at("2027-01-02T09:00")), 3);
  assert.equal(peak(B, at("2027-01-01T07:00"), at("2027-01-01T07:00")), 3);
  assert.equal(peak(B, at("2027-01-04T07:00"), at("2027-01-04T15:00")), 0);
  assert.equal(peak(B, at("2026-12-31T09:00"), at("2027-01-01T07:00")), 0);
  assert.equal(peak(B, at("2026-12-31T09:00"), at("2027-01-01T07:30")), 3);
});

test("different quantities on different dates take the peak, back-to-back bookings don't add up", () => {
  const b = [{ start: "2027-01-01T07:00", end: "2027-01-02T07:00", quantity: 2 },
             { start: "2027-01-02T07:00", end: "2027-01-03T07:00", quantity: 1 }];
  assert.equal(peak(b, at("2027-01-01T08:00"), at("2027-01-02T12:00")), 2);
  assert.equal(peak(b, at("2027-01-02T08:00"), at("2027-01-02T12:00")), 1);
});

test("an overdue loan (no end) blocks every later moment", () => {
  assert.equal(peak([{ start: "2026-11-01T07:00", end: null, quantity: 1 }], at("2030-01-01T09:00"), at("2030-01-01T12:00")), 1);
});
