# Time List After Date Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On the borrow request form, show only the date box at first; the time dropdown appears beside it once a date is chosen.

**Architecture:** One change in the form's existing `fill()` helper in `static/js/items-ui.js`: hide the time `<select>` while its date is empty, and label its empty option "Select time". The site-wide `[hidden] { display: none !important; }` rule (`static/css/style.css:38`) does the hiding; the `.dt-row` flex layout lets the date box take the full width while the time list is hidden.

**Tech Stack:** Plain JavaScript in the existing page script; Django templates unchanged.

**Spec:** No written spec. The user chose option A in conversation on 2026-11-23: "Date first, the time list appears after." Everything else about the time slots (office hours 7:00 AM–5:00 PM, 30-minute slots, grayed times, 3-hour minimum) stays as built.

## Global Constraints

- Empty option text in the time dropdown: `Select time`.
- No other behavior changes: slot lists, grayed times, server rules and error messages stay the same.
- Commit only when the user asks.

## Review Focus

1. Clearing the date again hides the time dropdown, and its value is cleared, so a hidden time can't be submitted.
2. Editing an existing request opens with both date boxes filled and both time dropdowns visible with the saved times.
3. Submitting with a date but no time still shows "Pick a date and a time." under that field.
4. The return time dropdown appears only when the return date is filled, even if the borrow date is set.
5. On a narrow phone screen, the date box alone fills the row and nothing overlaps once the time list appears.

---

### Task 1: Hide the time list until a date is chosen

**Files:**
- Modify: `static/js/items-ui.js` (the `fill` helper inside `openRequestForm`, around line 158-163)

**Interfaces:**
- Consumes: `R.slots.list(rules, kind, day, now, borrow)` and `R.slots.label(time)` from `static/js/slots.js` (unchanged).
- Produces: nothing new.

- [ ] **Step 1: Change `fill(select, kind, day, borrow, keep)`**

Set `select.hidden = !day` before building the options, and make the empty option read `Select time` in every case (replacing the current `Time` / `Pick a date` text). The existing "keep the chosen time only if it is still a valid slot" line already clears the value when `day` is empty, because the slot list is empty then.

- [ ] **Step 2: Syntax check**

Run: `node --check static/js/items-ui.js`
Expected: no output, exit code 0.

- [ ] **Step 3: Run the existing tests**

Run: `node --test jstests/` then `.venv/Scripts/python.exe manage.py test`
Expected: all JS tests pass (13); all Python tests pass (211).

- [ ] **Step 4: Check it in the running app (throwaway database, see `.claude/skills/verify/SKILL.md`)**

Open the borrow request form for an item and confirm, one line each:
- Before choosing a date: only the date box shows in both "Borrow Date and Time" and "Return Date and Time".
- After choosing a borrow date: the borrow time dropdown appears with "Select time" first; past or too-early times are grayed.
- Clearing the borrow date: its time dropdown disappears again.
- Choosing the return date: the return time dropdown appears; return times less than 3 hours after the pickup are grayed.
- Submitting with a date but no time: "Pick a date and a time." appears under that field.
- Edit Request on a submitted request: both times show filled in.
- Narrow window (about 375 px wide): the date box fills the row, then shares it once the time list appears.

Expected: every line holds. Delete the throwaway database afterwards.

- [ ] **Step 5: Commit (only when the user asks)**

```bash
git add static/js/items-ui.js
git commit -m "Show the time list only after a date is chosen"
```
