/* Minimal progressive enhancement. The app works without JS; this adds the theme toggle. */
(function () {
  "use strict";

  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("theme", theme); } catch (e) { /* storage may be unavailable */ }
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-theme-toggle]");
    if (!button) return;
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
})();
