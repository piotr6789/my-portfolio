/* The phone screen: the page is an empty shell; the figures come from /partials/mobile. The last
   figures of every period are kept in localStorage, so opening the app shows them at once, and
   fresh ones replace them as soon as the computer answers. */
(function () {
  "use strict";
  var body = document.getElementById("m-body");
  var status = document.getElementById("m-status");
  var PREFIX = "m:";
  var STALE_AFTER_MS = 60 * 1000; /* coming back to the app after this long fetches again */
  var period = read("period") || "1M";
  var turn = 0;
  var loadedAt = 0;

  function read(key) { try { return localStorage.getItem(PREFIX + key); } catch (e) { return null; } }
  function write(key, value) { try { localStorage.setItem(PREFIX + key, value); } catch (e) { /* full or private mode */ } }

  function time(ms) {
    var d = new Date(ms);
    return d.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  }
  function say(text) { status.hidden = !text; status.textContent = text || ""; }

  function load(choice) {
    period = choice;
    write("period", choice);
    var kept = read("snap:" + choice);
    if (kept) { body.innerHTML = kept; body.classList.remove("is-loading"); }
    else if (body.querySelector(".m-value")) body.classList.add("is-loading");
    var mine = ++turn;
    fetch("/partials/mobile?period=" + encodeURIComponent(choice), { headers: { Accept: "text/html" } })
      .then(function (response) {
        if (!response.ok) throw new Error(String(response.status));
        return response.text();
      })
      .then(function (html) {
        if (mine !== turn) return;
        write("snap:" + choice, html);
        write("at:" + choice, String(Date.now()));
        loadedAt = Date.now();
        body.innerHTML = html;
        body.classList.remove("is-loading");
        say("");
      })
      .catch(function () {
        if (mine !== turn) return;
        body.classList.remove("is-loading");
        var at = Number(read("at:" + choice));
        if (kept) say("Brak połączenia z komputerem. Stan z " + time(at) + ".");
        else {
          body.innerHTML = '<p class="muted">Nie udało się połączyć z komputerem.</p><button type="button" class="btn" data-retry>Spróbuj ponownie</button>';
          say("");
        }
      });
  }

  body.addEventListener("click", function (event) {
    var option = event.target.closest("[data-period]");
    if (option) { load(option.dataset.period); return; }
    if (event.target.closest("[data-retry]")) load(period);
  });
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && Date.now() - loadedAt > STALE_AFTER_MS) load(period);
  });

  load(period);
})();
