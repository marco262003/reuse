/* App shell shared by the user and admin sides: sidebar collapse, and links that open a collapsible form. */
(function () {
  // js/shared/sidebar_state.js sets the starting state before the page is drawn; this keeps the button in step.
  const state = window.reuseSidebar;
  const root = document.documentElement;
  const toggle = document.getElementById("collapse");
  const narrow = state && matchMedia(state.NARROW);

  function setCollapsed(on) {
    root.classList.toggle("collapsed", on);
    toggle.setAttribute("aria-label", on ? "Expand sidebar" : "Collapse sidebar");
    toggle.setAttribute("aria-expanded", String(!on));
    toggle.title = on ? "Expand sidebar" : "Collapse sidebar";
  }

  if (toggle && state) {
    setCollapsed(root.classList.contains("collapsed"));
    toggle.addEventListener("click", () => {
      const on = !root.classList.contains("collapsed");
      setCollapsed(on);
      if (!state.remembers(narrow.matches, state.rememberNarrow)) return; // user side: opening on a narrow window is temporary
      try { localStorage.setItem(state.KEY, on ? "collapsed" : "open"); } catch (e) { /* storage unavailable */ }
    });
    // Back/Forward can show a page kept from earlier, as it was then; another tab may have changed the choice since.
    window.addEventListener("pageshow", (e) => { if (e.persisted) setCollapsed(state.wanted()); });
    window.addEventListener("storage", (e) => { if (e.key === state.KEY) setCollapsed(state.wanted()); });
  }

  // <a href="#id" data-open-details> opens the <details id="id"> it points at (also on page load via the hash).
  function openDetails(id) {
    const el = id && document.getElementById(id);
    if (el && el.tagName === "DETAILS") {
      el.open = true;
      el.scrollIntoView({ behavior: "smooth", block: "start" });
      const first = el.querySelector("input:not([type=hidden]), select, textarea");
      if (first) first.focus({ preventScroll: true });
    }
  }
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-open-details]");
    if (!link) return;
    const id = (link.getAttribute("href") || "").split("#")[1];
    if (id && document.getElementById(id)) { e.preventDefault(); openDetails(id); history.replaceState(null, "", `#${id}`); }
  });
  if (location.hash) openDetails(location.hash.slice(1));
})();
