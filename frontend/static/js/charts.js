/* Hover/touch readout for area charts. Everything is pre-rendered by the server; this only
   shows a marker and a tooltip for the nearest point (data-series holds label/value per point). */
(function () {
  "use strict";

  function nearest(xs, target) {
    var best = 0;
    for (var i = 1; i < xs.length; i++) {
      if (Math.abs(xs[i] - target) < Math.abs(xs[best] - target)) best = i;
    }
    return best;
  }

  function show(chart, event) {
    var series = chart._series || (chart._series = JSON.parse(chart.dataset.series));
    var width = parseFloat(chart.dataset.width);
    var height = parseFloat(chart.dataset.height);
    var rect = chart.getBoundingClientRect();
    var ratio = Math.min(Math.max((event.clientX - rect.left) / rect.width, 0), 1);
    var point = series[nearest(series.map(function (p) { return p.x; }), ratio * width)];
    var marker = chart.querySelector(".area-marker");
    var tip = chart.querySelector(".chart-tooltip");
    var left = (point.x / width) * 100 + "%";
    marker.style.left = left;
    marker.firstElementChild.style.top = (point.y / height) * 100 + "%";
    var several = point.value.indexOf("\n") >= 0; /* compared lines: one row each */
    tip.textContent = point.label + (several ? "\n" : " · ") + point.value;
    chart.classList.add("is-active");
    /* keep the readout inside the chart at both ends */
    var half = tip.offsetWidth / 2;
    tip.style.left = Math.min(Math.max((point.x / width) * rect.width, half), rect.width - half) + "px";
  }

  /* Donut slices: full name and result next to the pointer. */
  function slice(event) {
    return event.target.closest && event.target.closest(".donut [data-name]");
  }

  function showSlice(part, event) {
    var donut = part.closest(".donut");
    var tip = donut.querySelector(".donut-tip");
    var result = tip.lastElementChild;
    var rect = donut.getBoundingClientRect();
    tip.firstElementChild.textContent = part.dataset.name;
    result.textContent = part.dataset.result;
    result.className = "num text-" + part.dataset.sign;
    tip.hidden = false;
    var half = tip.offsetWidth / 2;
    var x = Math.min(Math.max(event.clientX - rect.left, half), rect.width - half);
    tip.style.left = x + "px";
    tip.style.top = event.clientY - rect.top + "px";
  }

  document.addEventListener("pointermove", function (event) {
    var part = slice(event);
    if (part) showSlice(part, event);
    var chart = event.target.closest && event.target.closest(".area[data-series]");
    if (chart) show(chart, event);
  });
  document.addEventListener("pointerdown", function (event) {
    var part = slice(event);
    if (part) showSlice(part, event);
  });
  document.addEventListener("pointerout", function (event) {
    var part = slice(event);
    if (part && !(event.relatedTarget && part.contains(event.relatedTarget))) {
      part.closest(".donut").querySelector(".donut-tip").hidden = true;
    }
    var chart = event.target.closest && event.target.closest(".area[data-series]");
    if (chart && !chart.contains(event.relatedTarget)) chart.classList.remove("is-active");
  });
})();
