/* Time slots for the borrow request form: every 30 minutes within office hours.
 * Pickups start before closing, returns are taken until closing. A slot is grayed when it has
 * passed, or for returns, when it is less than min_hours after the pickup. The server checks
 * the same rules; slots are only how the form offers times. */
(function (root) {
  const STEP_MINUTES = 30;
  const minutes = (hhmm) => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; };
  const hhmm = (total) => `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;

  // rules = {opens, closes, min_hours}; kind = "borrow" | "return"; day = "YYYY-MM-DD"; borrow = Date or null.
  function list(rules, kind, day, now, borrow) {
    if (!day) return [];
    const last = minutes(rules.closes) - (kind === "borrow" ? STEP_MINUTES : 0);
    const earliest = kind === "return" && borrow ? borrow.getTime() + rules.min_hours * 3600000 : now.getTime();
    const slots = [];
    for (let t = minutes(rules.opens); t <= last; t += STEP_MINUTES) {
      const time = hhmm(t);
      slots.push({ time, disabled: new Date(`${day}T${time}`).getTime() < earliest });
    }
    return slots;
  }

  function label(time) {
    const [h, m] = time.split(":").map(Number);
    return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
  }

  // Most units in use at any moment in [start, end): mirrors committed_units on the server.
  // bookings = [{start, end, quantity}] with end null for an overdue loan. start === end asks about one moment.
  function peak(bookings, start, end) {
    const from = start.getTime();
    const stop = Math.max(end.getTime(), from + 1);
    const changes = [];
    bookings.forEach((b) => {
      const s = new Date(b.start).getTime();
      const e = b.end === null ? Infinity : new Date(b.end).getTime();
      if (s >= stop || e <= from) return;
      changes.push([Math.max(s, from), b.quantity]);
      if (e < stop) changes.push([e, -b.quantity]);
    });
    changes.sort((x, y) => x[0] - y[0] || x[1] - y[1]);  // a return counts before a pickup at the same moment
    let out = 0, most = 0;
    changes.forEach(([, q]) => { out += q; most = Math.max(most, out); });
    return most;
  }

  const api = { list, label, peak };
  if (typeof module === "object" && module.exports) module.exports = api;
  else (root.REUSE = root.REUSE || {}).slots = api;
})(typeof window !== "undefined" ? window : globalThis);
