/* Minimal progressive enhancement. The app works without JS; this adds the theme toggle. */
(function () {
  "use strict";

  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("theme", theme); } catch (e) { /* storage may be unavailable */ }
  }

  /* Segmented controls: mark the clicked option as pressed (htmx, if present, loads the data). */
  document.addEventListener("click", function (event) {
    var option = event.target.closest(".segmented button");
    if (!option) return;
    option.parentElement.querySelectorAll("button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b === option));
    });
  });

  /* Toast: any element with data-toast="message" shows it for ~3 seconds. */
  document.addEventListener("click", function (event) {
    var trigger = event.target.closest("[data-toast]");
    var region = document.querySelector(".toast-region");
    if (!trigger || !region) return;
    var toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = trigger.getAttribute("data-toast");
    region.appendChild(toast);
    setTimeout(function () { toast.remove(); }, 3200);
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-theme-toggle]");
    if (!button) return;
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
})();
