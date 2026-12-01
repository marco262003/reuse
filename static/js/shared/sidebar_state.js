/* Sidebar starting state. Loaded in <head> by partials/sidebar_state.html, so the sidebar is drawn in its final
   state (no flicker); shell.js reuses the same rule for clicks, Back/Forward and other tabs. */
(function (root) {
  const KEY = "reuse.sidebar";
  const NARROW = "(max-width: 650px)"; // same breakpoint as style.css

  // saved is "collapsed", "open" or null. The admin side keeps the saved choice on narrow windows too;
  // the user side always starts narrow windows collapsed.
  function startsCollapsed(saved, narrow, rememberNarrow) {
    if (saved === "collapsed") return true;
    if (!narrow) return false;
    return !(rememberNarrow && saved === "open");
  }

  // Whether a click should be saved for the next page.
  function remembers(narrow, rememberNarrow) {
    return !narrow || rememberNarrow;
  }

  const api = { KEY, NARROW, startsCollapsed, remembers };
  if (typeof module === "object" && module.exports) { module.exports = api; return; }

  const script = document.currentScript;
  api.rememberNarrow = !!(script && script.hasAttribute("data-remember-narrow"));
  api.saved = () => { try { return localStorage.getItem(KEY); } catch (e) { return null; } };
  api.wanted = () => startsCollapsed(api.saved(), matchMedia(NARROW).matches, api.rememberNarrow);
  root.reuseSidebar = api;
  if (api.wanted()) document.documentElement.classList.add("collapsed");
})(typeof window !== "undefined" ? window : globalThis);
