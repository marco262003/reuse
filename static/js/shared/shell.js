/* App shell shared by the user and admin sides: sidebar collapse, and links that open a collapsible form. */
(function () {
  // partials/sidebar_state.html sets the starting state before the page is drawn; this keeps the button in step.
  const KEY = "reuse.sidebar";
  const root = document.documentElement;
  const toggle = document.getElementById("collapse");
  const narrow = matchMedia("(max-width: 650px)"); // same breakpoint as style.css

  function setCollapsed(on) {
    root.classList.toggle("collapsed", on);
    toggle.setAttribute("aria-label", on ? "Expand sidebar" : "Collapse sidebar");
    toggle.setAttribute("aria-expanded", String(!on));
    toggle.title = on ? "Expand sidebar" : "Collapse sidebar";
  }

  if (toggle) {
    setCollapsed(root.classList.contains("collapsed"));
    toggle.addEventListener("click", () => {
      const on = !root.classList.contains("collapsed");
      setCollapsed(on);
      if (narrow.matches) return; // opening it on a narrow window is temporary
      try { localStorage.setItem(KEY, on ? "collapsed" : "open"); } catch (e) { /* storage unavailable */ }
    });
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
