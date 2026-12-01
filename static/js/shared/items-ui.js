/*
 * Pop-ups shared by several pages:
 *   item details -> request form -> "request submitted" -> edit / cancel
 *   request details, borrowing details, receipts
 */
(function () {
  const R = window.REUSE;
  const { esc, fmt } = R;

  const REASONS = [
    ["class_activity", "Class Activity"],
    ["school_project", "School Project"],
    ["org_event", "Organization Event"],
    ["faculty_staff", "Faculty/Staff Activity"],
    ["other", "Other"],
  ];

  const photo = (item) => `<img src="${esc(item.image_url || R.placeholder)}" alt="${esc(item.name)}">`;
  const row = (label, value) => `<dt>${esc(label)}</dt><dd>${value == null || value === "" ? "–" : value}</dd>`;
  // Every transaction has one receipt, numbered by its request ID.
  const receiptLink = (id) => `<button type="button" class="link-btn" data-receipt="${esc(id)}">View receipt ${esc(id)}</button>`;

  function availability(item) {
    if (item.is_available) return '<p class="avail avail-yes">AVAILABLE</p>';
    const back = R.backText(item);
    return `<p class="avail avail-no">UNAVAILABLE<span class="avail-reason">${esc(item.unavailable_reason)}</span>` +
      `${back && !back.none ? `<span class="avail-back">${esc(back.text)}</span>` : ""}</p>`;
  }

  // Click handling shared by every modal: the receipt button opens the receipt.
  function wireReceipts(modal) {
    modal.body.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-receipt]");
      if (chip) openReceipt(chip.dataset.receipt);
    });
  }

  // ---------------------------------------------------------------- item details
  async function openItem(itemId) {
    const res = await R.api.get(`/api/items/${itemId}/`);
    if (!res.ok) return R.toast(res.message || "We couldn't load this item.", "error");
    const item = res.item;

    let actions;
    if (item.is_available) {
      actions = item.pending_request_id
        ? '<button type="button" class="btn btn-primary btn-pending" data-act="pending">Pending</button>'
        : '<button type="button" class="btn btn-primary" data-act="request">Request Item</button>';
    } else {
      actions =
        '<button type="button" class="btn btn-outline" disabled>Request Item</button>' +
        `<button type="button" class="btn btn-primary" data-act="notify" ${item.subscribed ? "disabled" : ""}>${item.subscribed ? "Notification On" : "Notify When Available"}</button>`;
    }

    const modal = R.modal.open(
      `<div class="detail-layout">
         <div class="detail-media">${photo(item)}${availability(item)}</div>
         <dl class="kv">
           ${row("Item:", esc(item.name))}
           ${row("Category:", esc(item.category_label))}
           ${row("Description:", esc(item.description))}
           ${row("Quantity available:", item.available_qty)}
           ${row("Condition:", esc(item.condition_label))}
           ${row("Times borrowed:", item.times_borrowed)}
           ${row("Pickup/Return area:", esc(item.pickup_return_area))}
         </dl>
       </div>
       <div class="modal-actions">${actions}</div>`,
      { className: "modal-wide", label: item.name }
    );

    modal.body.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      if (btn.dataset.act === "request") { modal.close(); openRequestForm(item); }
      if (btn.dataset.act === "pending") { modal.close(); openRequestDetails(item.pending_request_id); }
      if (btn.dataset.act === "notify") {
        btn.disabled = true;
        const result = await R.api.post(`/api/items/${item.id}/subscribe/`);
        if (!result.ok) {
          btn.disabled = false;
          return R.toast(result.message || "We couldn't turn on notifications.", "error");
        }
        modal.close();
        const back = R.backText(item);
        R.modal.open(
          `<h2 class="modal-title">Notification Enabled <span class="check" aria-hidden="true">✓</span></h2>
           <p class="modal-text">You’ll be notified through your registered email, mobile number and REUSE web notifications when this item becomes available.</p>
           ${back && !back.none ? `<p class="modal-text"><strong>${esc(back.text)}.</strong></p>` : ""}`,
          { className: "modal-sm", label: "Notification enabled" }
        );
        R.changed();
      }
    });
  }

  // ---------------------------------------------------------------- request form (new + edit)
  function openRequestForm(item, existing = null) {
    const editing = Boolean(existing);
    const max = Math.max(1, item.lendable_qty);  // the dates decide how many are free; slots gray out below
    const qty = Math.min(existing ? existing.quantity : 1, max);
    const today = fmt.toDateInput(new Date());
    const v = existing
      ? {
          borrowDay: fmt.toDateInput(existing.borrow_at), borrowTime: fmt.toTimeInput(existing.borrow_at),
          returnDay: fmt.toDateInput(existing.return_at), returnTime: fmt.toTimeInput(existing.return_at),
          reason: existing.reason, other: existing.reason_other, details: existing.details,
        }
      : { borrowDay: "", borrowTime: "", returnDay: "", returnTime: "", reason: "", other: "", details: "" };

    const modal = R.modal.open(
      `<form id="request-form" novalidate>
         <h2 class="modal-title caps">Request “${esc(item.name)}”</h2>
         <div class="form-grid">
           <div class="form-field" data-field="borrow_date"><label for="rf-borrow">Borrow Date and Time</label>
             <div class="dt-row"><input class="control" id="rf-borrow" name="borrow_day" type="date" min="${today}" value="${esc(v.borrowDay)}">
               <select class="control" name="borrow_time" aria-label="Borrow time"></select></div><p class="field-error"></p></div>
           <div class="form-field" data-field="return_date"><label for="rf-return">Return Date and Time</label>
             <div class="dt-row"><input class="control" id="rf-return" name="return_day" type="date" min="${today}" value="${esc(v.returnDay)}">
               <select class="control" name="return_time" aria-label="Return time"></select></div><p class="field-error"></p></div>
         </div>
         <p class="muted" id="rf-booked" hidden></p>
         <div class="form-field" data-field="quantity"><label for="rf-qty">Quantity</label>
           <div class="qty-row">
             <button type="button" class="qty-btn" data-step="-1" aria-label="Decrease quantity">−</button>
             <input class="control" id="rf-qty" name="quantity" type="number" inputmode="numeric" min="1" max="${max}" value="${qty}">
             <button type="button" class="qty-btn" data-step="1" aria-label="Increase quantity">+</button>
             <span class="muted">${max} in total</span>
           </div><p class="field-error"></p></div>
         <div class="form-field" data-field="reason"><label for="rf-reason">Reason for Borrowing</label>
           <select class="control" id="rf-reason" name="reason"><option value="">Select a reason</option>
             ${REASONS.map(([val, label]) => `<option value="${val}" ${v.reason === val ? "selected" : ""}>${label}</option>`).join("")}
           </select><p class="field-error"></p></div>
         <div class="form-field" data-field="reason_other" id="rf-other-wrap" ${v.reason === "other" ? "" : "hidden"}><label for="rf-other">Specify your reason</label>
           <input class="control" id="rf-other" name="reason_other" maxlength="200" value="${esc(v.other)}"><p class="field-error"></p></div>
         <div class="form-field" data-field="details"><label for="rf-details">Additional details <span class="muted">(optional)</span></label>
           <textarea class="control" id="rf-details" name="details" rows="3" maxlength="500">${esc(v.details)}</textarea><p class="field-error"></p></div>
         <p class="form-alert is-error" id="rf-alert" role="alert" hidden></p>
         <div class="modal-actions"><button type="submit" class="btn btn-primary" id="rf-submit">${editing ? "Save Changes" : "Submit Request"}</button></div>
       </form>`,
      { label: `Request ${item.name}` }
    );

    const form = modal.body.querySelector("#request-form");
    const alertBox = form.querySelector("#rf-alert");
    const quantity = form.elements.quantity;
    const setQuantity = (n) => { quantity.value = Math.min(max, Math.max(1, Number(n) || 1)); refresh(); };
    quantity.addEventListener("change", () => setQuantity(quantity.value));
    form.querySelectorAll("[data-step]").forEach((btn) => {
      btn.addEventListener("click", () => setQuantity(Number(quantity.value) + Number(btn.dataset.step)));
    });
    form.elements.reason.addEventListener("change", (e) => {
      form.querySelector("#rf-other-wrap").hidden = e.target.value !== "other";
    });

    // Time lists: office hours in 30-minute slots. Passed times, returns less than the minimum
    // after the pickup, and times when too few units are free (approved bookings and loans) are
    // disabled (grayed). A chosen time that becomes disabled is cleared. The server re-checks all of it.
    const rules = JSON.parse(document.getElementById("borrow-rules").textContent);
    const { borrow_day: bDay, borrow_time: bTime, return_day: rDay, return_time: rTime } = form.elements;
    const bookedNote = form.querySelector("#rf-booked");
    let booked = { lendable: item.lendable_qty, bookings: [] };
    const fill = (select, kind, day, borrow, keep = select.value) => {
      const left = booked.lendable - (Number(quantity.value) || 1);
      const slots = R.slots.list(rules, kind, day, new Date(), borrow).map((s) => {
        const at = new Date(`${day}T${s.time}`);
        const busy = kind === "borrow" ? R.slots.peak(booked.bookings, at, at) : borrow && R.slots.peak(booked.bookings, borrow, at);
        return { ...s, booked: !s.disabled && busy > left };
      });
      select.disabled = !day;  // grayed until a date is chosen
      select.innerHTML = `<option value="">Select time</option>` + slots.map((s) =>
        `<option value="${s.time}"${s.disabled || s.booked ? " disabled" : ""}>${R.slots.label(s.time)}${s.booked ? " — booked" : ""}</option>`).join("");
      if (slots.some((s) => s.time === keep && !s.disabled && !s.booked)) select.value = keep;
      return slots;
    };
    const refresh = (keepBorrow = bTime.value, keepReturn = rTime.value) => {
      const open = fill(bTime, "borrow", bDay.value, null, keepBorrow).filter((s) => !s.disabled);
      const full = open.length > 0 && open.every((s) => s.booked);
      form.querySelector('[data-field="borrow_date"] .field-error').textContent = full ? "Fully booked this day." : "";
      rDay.min = bDay.value || today;
      const borrow = bDay.value && bTime.value ? new Date(`${bDay.value}T${bTime.value}`) : null;
      fill(rTime, "return", rDay.value, borrow, keepReturn);
    };
    [bDay, bTime, rDay].forEach((el) => el.addEventListener("change", () => refresh()));
    refresh(v.borrowTime, v.returnTime);  // an old request keeps its times only if they are still valid slots
    R.api.get(`/api/items/${item.id}/bookings/`).then((res) => {
      if (!res.ok) return;  // nothing grayed; the server still refuses booked dates
      booked = res;
      const shown = res.bookings.slice(0, 5).map((b) => `${fmt.dateTime(b.start)} – ${b.end ? fmt.dateTime(b.end) : "until returned"} (${b.quantity} of ${res.lendable})`);
      bookedNote.hidden = !shown.length;
      bookedNote.textContent = shown.length ? `Already booked: ${shown.join("; ")}` : "";
      refresh();
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      R.clearErrors(form);
      R.alert(alertBox, "");
      setQuantity(quantity.value);
      const body = {
        item_id: item.id,
        quantity: Number(quantity.value),
        borrow_date: bDay.value, borrow_time: bTime.value,
        return_date: rDay.value, return_time: rTime.value,
        reason: form.elements.reason.value, reason_other: form.elements.reason_other.value.trim(),
        details: form.elements.details.value.trim(),
      };

      // Quick checks for a faster answer. The server repeats every check.
      const errors = {};
      ["borrow", "return"].forEach((k) => {
        if (!body[`${k}_date`] || !body[`${k}_time`]) errors[`${k}_date`] = "Pick a date and a time.";
      });
      if (!body.reason) errors.reason = "Select a reason for borrowing.";
      if (body.reason === "other" && body.reason_other.length < 3) errors.reason_other = "Tell us the specific reason.";
      if (Object.keys(errors).length) { R.showErrors(form, errors); return; }

      const submit = form.querySelector("#rf-submit");
      const label = submit.textContent;
      submit.disabled = true;
      submit.textContent = "Saving…";
      const res = editing
        ? await R.api.patch(`/api/requests/${existing.id}/`, body)
        : await R.api.post("/api/requests/", body);
      submit.disabled = false;
      submit.textContent = label;

      if (!res.ok) {
        R.showErrors(form, res.errors);
        R.alert(alertBox, res.message || "We couldn't save your request. Please try again.");
        return;
      }
      modal.close();
      openSubmitted(res.request, editing ? "updated" : "submitted");
      R.changed();
    });
  }

  // ---------------------------------------------------------------- cancel
  async function cancelRequest(req) {
    const approved = req.status === "approved";
    const yes = await R.confirm({
      title: approved ? "Cancel this reservation?" : "Cancel this request?",
      message: approved
        ? "The reserved quantity will be released. To borrow this item again, you’ll need to submit a new request."
        : "This request will be canceled and kept in your history.",
      confirmText: approved ? "Cancel reservation" : "Cancel request",
      cancelText: "Keep it",
    });
    if (!yes) return false;
    const res = await R.api.post(`/api/requests/${req.id}/cancel/`);
    if (!res.ok) { R.toast(res.message || "We couldn't cancel this request.", "error"); return false; }
    R.toast(approved ? "Reservation canceled." : "Request canceled.", "success");
    R.changed();
    return true;
  }

  // ---------------------------------------------------------------- "Request Submitted!"
  function openSubmitted(req, mode = "submitted") {
    const modal = R.modal.open(
      `<h2 class="modal-title">Request ${mode === "updated" ? "Updated" : "Submitted"}! <span class="check" aria-hidden="true">✓</span></h2>
       <p class="modal-text">Your request has been ${mode} successfully.</p>
       <p class="modal-text">Request ID: <strong>${esc(req.id)}</strong></p>
       <p class="modal-text">Status: ${R.badge(req.status, req.status_label)}</p>
       <p><button type="button" class="link-btn" data-receipt="${esc(req.id)}">View receipt</button></p>
       <div class="modal-actions">
         <button type="button" class="btn btn-outline" data-act="cancel">Cancel Request</button>
         <button type="button" class="btn btn-primary" data-act="edit">Edit Request</button>
       </div>`,
      { className: "modal-sm", label: "Request submitted" }
    );
    wireReceipts(modal);
    modal.body.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      if (btn.dataset.act === "cancel") { if (await cancelRequest(req)) modal.close(); }
      if (btn.dataset.act === "edit") {
        const res = await R.api.get(`/api/items/${req.item.id}/`);
        if (!res.ok) return R.toast(res.message || "We couldn't load this item.", "error");
        modal.close();
        openRequestForm(res.item, req);
      }
    });
  }

  // ---------------------------------------------------------------- request details
  async function openRequestDetails(requestId) {
    const first = await R.api.get(`/api/requests/${requestId}/`);
    if (!first.ok) return R.toast(first.message || "We couldn't load this request.", "error");
    const req = first.request;
    const itemRes = await R.api.get(`/api/items/${req.item.id}/`);
    const item = itemRes.ok ? itemRes.item : null;

    const rejected = req.status === "rejected" && req.rejection_reason
      ? `<div class="notice notice-error"><strong>Reason for rejection:</strong> ${esc(req.rejection_reason)}</div>` : "";
    const approvedNote = req.status === "approved"
      ? '<div class="notice notice-info">This reservation can’t be edited. To change it, cancel it first, then submit a new request.</div>' : "";

    let actions = "";
    if (req.status === "pending") {
      actions = '<button type="button" class="btn btn-outline" data-act="cancel">Cancel Request</button><button type="button" class="btn btn-primary" data-act="edit">Edit Request</button>';
    } else if (req.status === "approved") {
      actions = '<button type="button" class="btn btn-outline" data-act="cancel">Cancel Reservation</button>';
    }

    const modal = R.modal.open(
      `<div class="detail-layout">
         <div class="detail-media">${photo(req.item)}<p class="avail" style="text-align:center">${R.badge(req.status, req.status_label)}</p></div>
         <dl class="kv">
           ${row("Request ID:", esc(req.id))}
           ${row("Item:", esc(req.item.name))}
           ${row("Category:", esc(req.item.category_label))}
           ${item ? row("Description:", esc(item.description)) : ""}
           ${item ? row("Condition:", esc(item.condition_label)) : ""}
           ${item ? row("Pickup/Return area:", esc(item.pickup_return_area)) : ""}
           ${row("Quantity requested:", req.quantity)}
           ${row("Requested on:", fmt.long(req.created_at))}
           ${row("Borrow:", fmt.long(req.borrow_at))}
           ${row("Return:", fmt.long(req.return_at))}
           ${row("Reason for borrowing:", esc(req.purpose))}
           ${row("Status:", esc(req.status_label))}
           ${row("Receipt:", receiptLink(req.receipt_id))}
         </dl>
       </div>
       ${rejected}${approvedNote}
       ${actions ? `<div class="modal-actions">${actions}</div>` : ""}`,
      { className: "modal-wide", label: `Request ${req.id}` }
    );
    wireReceipts(modal);
    modal.body.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      if (btn.dataset.act === "cancel") { if (await cancelRequest(req)) modal.close(); }
      if (btn.dataset.act === "edit") {
        const res = await R.api.get(`/api/items/${req.item.id}/`);
        if (!res.ok) return R.toast(res.message || "We couldn't load this item.", "error");
        modal.close();
        openRequestForm(res.item, req);
      }
    });
  }

  // ---------------------------------------------------------------- borrowing details
  async function openBorrowing(borrowingId) {
    const res = await R.api.get(`/api/borrowings/${borrowingId}/`);
    if (!res.ok) return R.toast(res.message || "We couldn't load this borrowing.", "error");
    const b = res.borrowing;
    const modal = R.modal.open(
      `<div class="detail-layout">
         <div class="detail-media">${photo(b.item)}</div>
         <dl class="kv">
           ${row("Borrowing ID:", esc(b.id))}
           ${row("Item Name:", esc(b.item.name))}
           ${row("Category:", esc(b.item.category_label))}
           ${row("Quantity:", b.quantity)}
           ${row("Borrowed on:", fmt.long(b.picked_up_at))}
           ${row("Due on:", fmt.long(b.due_at))}
           ${b.status === "returned" && b.returned_at ? row("Returned on:", fmt.long(b.returned_at)) : ""}
           ${row("Purpose:", esc(b.purpose))}
           ${row("Pickup Location:", esc(b.pickup_area))}
           ${row("Return Location:", esc(b.return_area))}
           ${row("Status:", R.badge(b.status, b.status_label))}
           ${row("Receipt:", receiptLink(b.receipt_id))}
         </dl>
       </div>`,
      { className: "modal-wide", label: `Borrowing ${b.id}` }
    );
    wireReceipts(modal);
  }

  // A history card may be a returned borrowing or a canceled reservation.
  function openRecord(kind, id) {
    return kind === "reservation" ? openRequestDetails(id) : openBorrowing(id);
  }

  // ---------------------------------------------------------------- receipt
  async function openReceipt(refId) {
    const res = await R.api.get(`/api/receipts/${refId}/`);
    if (!res.ok) return R.toast(res.message || "We couldn't load this receipt.", "error");
    const r = res.receipt;
    const modal = R.modal.open(
      `<article>
         <h2 class="modal-title">Receipt ${esc(r.id)}</h2>
         <dl class="kv">
           ${row("Request ID:", esc(r.request_id))}
           ${r.approval_id ? row("Approval ID:", esc(r.approval_id)) : ""}
           ${r.borrowing_id ? row("Borrowing ID:", esc(r.borrowing_id)) : ""}
           ${r.return_id ? row("Return ID:", esc(r.return_id)) : ""}
           ${row("Item:", esc(r.item))}
           ${row("Quantity:", r.quantity)}
           ${row("Requester:", `${esc(r.requester.name)} (${esc(r.requester.user_type)})<br>${esc(r.requester.email)}`)}
           ${row("Requested on:", fmt.long(r.requested_at))}
           ${r.approved_at ? row("Approved on:", fmt.long(r.approved_at)) : ""}
           ${row("Borrow date:", fmt.long(r.borrow_at))}
           ${row("Return date:", fmt.long(r.return_at))}
           ${r.picked_up_at ? row("Picked up on:", fmt.long(r.picked_up_at)) : ""}
           ${r.return_id && r.returned_at ? row("Returned on:", fmt.long(r.returned_at)) : ""}
           ${row("Status:", esc(r.status))}
           ${row("Reason for borrowing:", esc(r.purpose))}
         </dl>
         <div class="modal-actions"><button type="button" class="btn btn-outline btn-sm" data-print>Print receipt</button></div>
       </article>`,
      { className: "modal-wide", label: `Receipt ${r.id}` }
    );
    modal.body.querySelector("[data-print]").addEventListener("click", () => window.print());
  }

  R.ItemUI = { openItem, openRequestForm, openSubmitted, openRequestDetails, openBorrowing, openRecord, openReceipt, cancelRequest };
})();
