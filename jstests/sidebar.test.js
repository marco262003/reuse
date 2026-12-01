// Run with:  node --test jstests/
const test = require("node:test");
const assert = require("node:assert/strict");
const { startsCollapsed, remembers } = require("../static/js/shared/sidebar_state.js");

test("a wide window follows the saved choice", () => {
  for (const admin of [true, false]) {
    assert.equal(startsCollapsed("collapsed", false, admin), true);
    assert.equal(startsCollapsed("open", false, admin), false);
    assert.equal(startsCollapsed(null, false, admin), false);
  }
});

test("admin side: a narrow window keeps the saved choice too", () => {
  assert.equal(startsCollapsed("open", true, true), false);
  assert.equal(startsCollapsed("collapsed", true, true), true);
  assert.equal(startsCollapsed(null, true, true), true); // nothing saved yet: start collapsed
});

test("user side: a narrow window always starts collapsed (unchanged)", () => {
  for (const saved of ["open", "collapsed", null]) assert.equal(startsCollapsed(saved, true, false), true);
});

test("a click is saved on wide windows, and on narrow ones only on the admin side", () => {
  assert.equal(remembers(false, true), true);
  assert.equal(remembers(false, false), true);
  assert.equal(remembers(true, true), true);
  assert.equal(remembers(true, false), false);
});
