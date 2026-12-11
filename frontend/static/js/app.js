/* Register the service worker (installable app, offline shell). */
if ("serviceWorker" in navigator) {
  window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
}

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

  /* Count-up for the headline value when a page appears. The server-rendered text is restored at
     the end, so the final figure is always exactly what the server computed. */
  function countUp() {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (document.documentElement.dataset.motion === "off") return;
    var format = new Intl.NumberFormat("pl-PL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    document.querySelectorAll("[data-countup]").forEach(function (el) {
      var to = parseFloat(el.dataset.countup);
      var from = to * 0.92;
      var final = el.textContent;
      var suffix = "\u00a0" + (el.dataset.suffix || "");
      var started = performance.now();
      (function tick(now) {
        var t = Math.min((now - started) / 800, 1);
        var eased = 1 - Math.pow(1 - t, 3);
        el.textContent = t < 1 ? format.format(from + (to - from) * eased) + suffix : final;
        if (t < 1) requestAnimationFrame(tick);
      })(started);
    });
  }

  /* Mark the current theme on the settings screen's segmented control. */
  function markTheme() {
    var current = document.documentElement.dataset.theme;
    document.querySelectorAll("[data-theme-set]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-theme-set") === current));
    });
  }

  /* Extra figures (<input data-show="twr">): off until switched on, then remembered. The state
     lives on <html>, so it survives reloading the card for another period. */
  var EXTRAS = ["twr", "mwr"];
  EXTRAS.forEach(function (name) {
    try {
      if (localStorage.getItem("show-" + name)) document.documentElement.setAttribute("data-show-" + name, "");
    } catch (e) { /* storage may be unavailable */ }
  });
  function markExtras() {
    document.querySelectorAll("[data-show]").forEach(function (input) {
      input.checked = document.documentElement.hasAttribute("data-show-" + input.dataset.show);
    });
  }
  document.addEventListener("change", function (event) {
    var input = event.target.closest("[data-show]");
    if (!input) return;
    document.documentElement.toggleAttribute("data-show-" + input.dataset.show, input.checked);
    try {
      if (input.checked) localStorage.setItem("show-" + input.dataset.show, "1");
      else localStorage.removeItem("show-" + input.dataset.show);
    } catch (e) { /* storage may be unavailable */ }
  });
  document.body.addEventListener("htmx:afterSwap", markExtras);

  function onPage() { countUp(); markTheme(); markExtras(); }
  document.addEventListener("DOMContentLoaded", onPage);
  document.addEventListener("page:loaded", onPage);

  /* A posted form (import, price refresh, saving) can take a while: show it on its button. */
  document.addEventListener("submit", function (event) {
    var button = event.submitter;
    if (!button) return;
    button.classList.add("is-busy");
    button.setAttribute("aria-busy", "true");
    setTimeout(function () { button.disabled = true; }, 0); /* after the form has read it */
  });

  /* Explicit theme choice on the settings screen: <button data-theme-set="light|dark">. */
  document.addEventListener("click", function (event) {
    var choice = event.target.closest("[data-theme-set]");
    if (!choice) return;
    setTheme(choice.getAttribute("data-theme-set"));
    choice.parentElement.querySelectorAll("button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b === choice));
    });
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-theme-toggle]");
    if (!button) return;
    setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });

  /* htmx request failed (server error or no connection): say so instead of leaving a spinner. */
  function showToast(message) {
    var region = document.querySelector(".toast-region");
    if (!region) return;
    var toast = document.createElement("div");
    toast.className = "toast";
    toast.textContent = message;
    region.appendChild(toast);
    setTimeout(function () { toast.remove(); }, 4500);
  }
  document.body.addEventListener("htmx:responseError", function () {
    showToast("Nie udało się wczytać danych. Spróbuj ponownie.");
  });
  document.body.addEventListener("htmx:sendError", function () {
    showToast("Brak połączenia z aplikacją.");
  });
})();
