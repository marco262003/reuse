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

  const api = { list, label };
  if (typeof module === "object" && module.exports) module.exports = api;
  else (root.REUSE = root.REUSE || {}).slots = api;
})(typeof window !== "undefined" ? window : globalThis);
