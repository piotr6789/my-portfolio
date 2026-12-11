/* Instant navigation: a click switches to the new page at once, showing its skeleton, and the real
   content replaces it as soon as the server answers. Without JavaScript the links work as usual. */
(function () {
  "use strict";
  var request = null;
  var shown = location.pathname + location.search;

  function skeleton(path) {
    var key = path === "/" ? "dashboard" : path.split("/")[1];
    var template = document.querySelector('template[data-skeleton="' + key + '"]') ||
      document.querySelector('template[data-skeleton="default"]');
    return document.importNode(template.content, true);
  }

  function markCurrent(path) {
    document.querySelectorAll(".nav-link").forEach(function (link) {
      if (link.getAttribute("href") === path) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
  }

  /* Parts outside the page area that depend on the page or the chosen currency. */
  function replaceChrome(doc) {
    [".display-switch", ".nav", ".tabbar"].forEach(function (selector) {
      var fresh = doc.querySelectorAll(selector);
      document.querySelectorAll(selector).forEach(function (old, i) {
        if (fresh[i]) old.replaceWith(document.importNode(fresh[i], true));
      });
    });
  }

  function visit(href, push) {
    var url = new URL(href, location.href);
    var page = document.getElementById("page");
    var sameScreen = url.pathname === "/display"; /* a currency change stays where we are */
    var path = sameScreen ? location.pathname : url.pathname;
    /* the link was rendered before the period buttons changed the address */
    if (sameScreen) url.searchParams.set("next", location.pathname + location.search);
    if (request) request.abort();
    request = new AbortController();

    page.replaceChildren(skeleton(path));
    page.setAttribute("aria-busy", "true");
    if (!sameScreen) {
      markCurrent(path);
      if (push) history.pushState(null, "", url.href);
      window.scrollTo(0, 0);
    }

    fetch(url.href, { signal: request.signal, headers: { Accept: "text/html" }, cache: "no-store" })
      .then(function (response) {
        return response.text().then(function (html) {
          var doc = new DOMParser().parseFromString(html, "text/html");
          var next = doc.getElementById("page");
          if (!next) { location.assign(url.href); return; }
          var landed = new URL(response.url);
          landed.hash = url.hash;
          if (response.redirected) history.replaceState(null, "", landed.href);
          shown = landed.pathname + landed.search;
          document.title = doc.title;
          page.replaceChildren.apply(page, Array.from(document.importNode(next, true).childNodes));
          page.removeAttribute("aria-busy");
          replaceChrome(doc);
          if (window.htmx) window.htmx.process(page);
          document.dispatchEvent(new CustomEvent("page:loaded"));
          var target = url.hash && document.getElementById(url.hash.slice(1));
          if (target) target.scrollIntoView();
        });
      })
      .catch(function (error) {
        if (error.name !== "AbortError") location.assign(url.href);
      });
  }

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey) return;
    var link = event.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("download")) return;
    var url = new URL(link.href);
    if (url.origin !== location.origin || /^\/(static|api|metrics|health|ready)/.test(url.pathname)) return;
    if (url.hash && url.pathname === location.pathname && url.search === location.search) return;
    event.preventDefault();
    visit(url.href, true);
  });

  /* The period buttons swap only their card; keep the address in step so a reload shows the same. */
  document.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-address]");
    if (!button) return;
    history.replaceState(null, "", button.getAttribute("data-address"));
    shown = location.pathname + location.search;
  });

  window.addEventListener("popstate", function () {
    if (location.pathname + location.search !== shown) visit(location.href, false);
  });
})();
